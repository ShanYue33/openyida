import copy
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys
import unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
with patch.dict(os.environ,{'YIDA_ENV_PROFILE':'formal','YIDA_RUNTIME_CONFIG_PATH':str(BASE/'formal-runtime-config.json'),'YIDA_WRITE_ENABLED':'false','DINGTALK_NOTIFY_ENABLED':'false','YIDA_HARD_RULES_ENABLED':'false'}):
    import review_core as core
    import punctuation_review as punctuation
def no_network(*a,**k):raise AssertionError('No network permitted in tests')
def payload(text='',**kw):
    p={'mode':'trial','documentTitle':'合成事项报告','documentType':'报告','bodyText':text,'attachmentTitles':[]}
    p.update(kw)
    return p
def review(p,items=()):
    parsed={'parseSuccess':True,'details':copy.deepcopy(list(items))}
    core.apply_deterministic_reviews(p,parsed)
    return parsed
def punc(p):return [d for d in review(p)['details'] if punctuation.is_detail(d)]

class PunctuationTests(unittest.TestCase):
    def setUp(self):
        environment=patch.dict(os.environ,{'YIDA_HARD_RULES_ENABLED':'false','DINGTALK_NOTIFY_ENABLED':'false'})
        network=patch.object(socket.socket,'connect',no_network)
        environment.start();self.addCleanup(environment.stop)
        network.start();self.addCleanup(network.stop)
    def test_live_f1_punctuation_relabel_is_not_red(self):
        d={'issueTitle':'标题标点缺失且文种使用错误','riskLevel':'红色风险','rule':'F1 文种适用性','location':'公文标题','originalSnippet':'关于资料归档（演练的请示','description':'标题中缺少右括号，导致文种识别混乱，属于文种与标题格式严重不规范。','suggestion':'建议修改标题为“关于资料归档演练的请示”，补全右括号并规范文种位置。','handleType':'修改后再提交'}
        r=review(payload('妥否，请批示。',documentTitle=d['originalSnippet'],documentType='请示'),[d])
        self.assertEqual((r['redCount'],r['yellowCount']),(0,0))
        self.assertEqual(core.decide_route(r['redCount'],r['reviewConclusion']),'pass_to_review')

    def test_real_wrong_document_type_stays_red_even_with_bracket(self):
        d={'issueTitle':'文种错误','riskLevel':'红色风险','rule':'F1 文种适用性','location':'公文标题','originalSnippet':'关于资料归档（演练的报告','description':'标题括号不全，文种应使用请示。','suggestion':'应使用请示，不应以报告替代事前审批。','handleType':'修改后再提交'}
        r=review(payload('妥否，请批示。',documentTitle=d['originalSnippet'],documentType='请示'),[d])
        self.assertEqual(r['redCount'],1)

    def test_real_semantic_f1_stays_red(self):
        d={'issueTitle':'请示不适用','riskLevel':'红色风险','rule':'F1 文种适用性','location':'公文标题','originalSnippet':'关于资料归档（演练的请示','description':'标题括号缺失，且事项已经完成，属于事后请示，标题格式及文种不适用。','suggestion':'应改用报告。','handleType':'修改后再提交'}
        r=review(payload('事项已经完成。',documentTitle=d['originalSnippet'],documentType='请示'),[d])
        self.assertEqual(r['redCount'],1)

    def test_health_contract(self):self.assertTrue(core.punctuation_health()['selfTestPassed'])

    def test_user_time_example_is_exact_yellow_and_pass(self):
        p=payload('由下午14；35起飞的CZ87')
        result=review(p)
        self.assertEqual(len(result['details']),1)
        d=result['details'][0]
        self.assertEqual(d['issueTitle'],'时间分隔符误用')
        self.assertIn('14:35',d['suggestion'])
        self.assertEqual(d['riskLevel'],'黄色预警')
        self.assertEqual(d['handleType'],'人工确认')
        self.assertEqual(result['redCount'],0)
        self.assertEqual(core.decide_route(result['redCount'],result['reviewConclusion']),'pass_to_review')
        self.assertEqual(p['bodyText'][d['sourceRef']['start']:d['sourceRef']['end']],'14；35')

    def test_only_three_authored_sources(self):
        p=payload('正文，，',documentTitle='标题（',attachmentTitles=['附件）.pdf'],companyName='主体，，',summary='摘要（',documentNo='编号）',title='别名，，',content='污染（')
        items=punc(p)
        self.assertEqual(len(items),1)
        self.assertEqual({d['sourceRef']['kind'] for d in items},{'body'})

    def test_model_short_or_red_punctuation_cannot_bypass_yellow(self):
        d={'issueTitle':'重复逗号','rule':'K4 标点与文字表述规范','originalSnippet':'，，','location':'正文','description':'重复逗号。','suggestion':'删除一个。','riskLevel':'红色风险','handleType':'修改后再提交'}
        result=review(payload('请核对，，'),[d])
        self.assertEqual(len(result['details']),1)
        self.assertEqual((result['redCount'],result['yellowCount']),(0,1))

    def test_forged_ref_detector_and_rewritten_quote_do_not_bypass(self):
        d={'issueTitle':'引号不配对','rule':'K4 标点与文字表述规范','originalSnippet':'请使用“新版模板”完成申报。','location':'正文','description':'引号错误','suggestion':'核对','riskLevel':'红色风险','sourceRef':{'sourceId':'body','start':0},'_detectorId':'time'}
        result=review(payload('请使用“新版模板“完成申报。'),[d])
        self.assertEqual(len(result['details']),0)
        self.assertEqual(result['redCount'],0)

    def test_numbered_lists_and_unmatched_symbols_have_no_pair_check(self):
        for text in ('1）物料退出后处理。\n2）安排复核。',
                     '计算依据：1)2026年费用。\n2）按比例测算。',
                     '“一段未闭合。', '关于事项（说明的报告'):
            with self.subTest(text=text):
                self.assertFalse(any(d['issueTitle']=='成对符号不匹配'
                                     for d in review(payload(text))['details']))

    def test_model_pair_claims_are_removed_before_counts_and_summary(self):
        claims=[
            {'rule':'K4 标点与文字表述规范','issueTitle':'成对符号不匹配',
             'description':'1）被认为右括号缺失。'},
            {'rule':'F4 正文格式规范','issueTitle':'正文括号不配对',
             'description':'左括号缺失。'},
            {'rule':'F1 文种适用性','issueTitle':'标题标点缺失',
             'description':'标题中缺少右括号，导致文种识别混乱。'},
        ]
        for claim in claims:
            item=dict(claim,originalSnippet='1）物料退出后处理。',location='正文',
                      suggestion='补齐右括号。',riskLevel='红色风险',handleType='修改后再提交')
            with self.subTest(rule=item['rule']):
                result=review(payload('1）物料退出后处理。'),[item])
                self.assertEqual(result['details'],[])
                self.assertEqual((result['redCount'],result['yellowCount']),(0,0))
                self.assertNotIn('括号',result['riskSummary'])

    def test_other_punctuation_checks_still_emit_source_bound_findings(self):
        result=review(payload('下午14；35起飞，手续齐全，，另请核对）.中文。'))
        self.assertEqual({d['issueTitle'] for d in result['details']},
                         {'时间分隔符误用','标点符号重复','中英文句号混用'})
        self.assertEqual(result['yellowCount'],3)

    def test_multiple_same_rule_and_same_text_positions_preserved(self):
        result=review(payload('请提交，，\n请提交，，\n补充（材料'))
        self.assertEqual(len(result['details']),2)
        rows=core.build_record_detail_rows(result['details'],core.REVIEW_RECORD_FIELDS)
        self.assertEqual(len(core.deduplicate_review_detail_rows(rows,core.REVIEW_RECORD_FIELDS)),2)
        source_fields=next(iter(core.FORM_CONFIGS.values())) if hasattr(core,'FORM_CONFIGS') else core.REVIEW_RECORD_FIELDS
        self.assertEqual(len(core.deduplicate_source_detail_rows(rows,core.REVIEW_RECORD_FIELDS)),2)

    def test_result_repeated_finalization_is_idempotent(self):
        p=payload('由下午14；35起飞，手续齐全，，')
        result=review(p)
        before=copy.deepcopy(result['details'])
        core.apply_deterministic_reviews(p,result)
        self.assertEqual(before,result['details'])

    def test_snippet_centres_error_beyond_display_limit(self):
        p=payload('甲'*150+'，，'+'乙'*150)
        d=punc(p)[0]
        self.assertLessEqual(len(d['originalSnippet']),60)
        self.assertIn('，，',d['originalSnippet'])

    def test_table_cells_do_not_balance_each_other(self):
        rich='<table><tr><td>甲（</td><td>乙）</td></tr></table>'
        items=punc(payload(core.rich_text_to_plain_text(rich),_bodyRichText=rich))
        self.assertEqual(items,[])

    def test_incomplete_rich_text_cannot_prove_unpaired_mark(self):
        rich='<table><tr><td>说明（'
        items=punc(payload(core.rich_text_to_plain_text(rich),_bodyRichText=rich))
        self.assertEqual(items,[])

    def test_long_document_pairs_checked_after_full_reassembly(self):
        p=payload('“'+('长文内容。'*3000)+'”由下午14；35起飞。')
        self.assertEqual([d['issueTitle'] for d in punc(p)],['时间分隔符误用'])

    def test_unverified_amount_requires_semantics_beside_punctuation(self):
        d={'issueTitle':'金额不一致','rule':'K3 金额、币种及计量单位完整规范','originalSnippet':'合计金额100元','location':'正文','description':'金额与明细不一致。','suggestion':'核对金额。','riskLevel':'红色风险','handleType':'修改后再提交'}
        r=review(payload('合计金额100元，，'),[d])
        self.assertEqual((r['redCount'],r['yellowCount']),(0,1))
        self.assertEqual(r['amountReviewPendingCount'],1)
        self.assertIn('复核未完成',r['riskSummary'])

    def test_history_reconciles_each_issue_with_real_core(self):
        fields=core.REVIEW_RECORD_FIELDS
        old=core.build_record_detail_rows(punc(payload('先提交，，\n后核对；；')),fields)
        current=core.build_record_detail_rows(punc(payload('先提交，\n后核对；；')),fields)
        form=next(iter(core.FORM_SOURCE_FIELDS))
        form_data={fields['sourceFormUuid']:form,fields['sourceInstanceId']:'SOURCE',fields['reviewStatus']:'审查完成',fields['detailTable']:old}
        records=[{'formInstId':'OLD','formData':form_data}]
        with patch.dict(os.environ,{'YIDA_WRITE_USER_ID':'test-writer'}), \
             patch.object(core,'dingtalk_yida_write_openapi_context',return_value=('app','user','fake','fake')), \
             patch.object(core,'fetch_dingtalk_yida_form_instance_ids_by_search',return_value={'data':['OLD']}), \
             patch.object(core,'extract_form_instance_ids_from_response',return_value=['OLD']), \
             patch.object(core,'fetch_dingtalk_yida_form_instances_by_ids',return_value=records), \
             patch.object(core,'update_review_record_detail_subtable') as write:
            count,_=core.reconcile_historical_review_detail_resolution({'sourceFormUuid':form,'sourceFormInstId':'SOURCE'},{'K4'},'CURRENT',current)
        self.assertEqual(count,1)
        self.assertEqual(len(write.call_args_list),1)
        new_rows=write.call_args.args[2]
        self.assertEqual(len(new_rows),3)
        self.assertEqual(new_rows[0][fields['detailResolved']],'本轮检出')
        self.assertEqual(sorted(r[fields['detailResolved']] for r in new_rows[1:]),
                         ['本轮仍检出','本轮未再检出'])
        self.assertTrue(all(r[fields['detailResolved']]=='否' for r in old))

    def test_identical_history_occurrences_match_one_to_one(self):
        fields=core.REVIEW_RECORD_FIELDS
        old=core.build_record_detail_rows(punc(payload('提交，，\n提交，，')),fields)
        current=core.build_record_detail_rows(punc(payload('提交，\n提交，，')),fields)
        self.assertEqual(punctuation.unmatched_historical_rows(old,current,fields,core.simple_text_value),{0})

    def test_attachment_punctuation_preserved_through_live_hydration(self):
        fields=core.FORM_SOURCE_FIELDS[next(iter(core.FORM_SOURCE_FIELDS))]
        names=['“方案.pdf','时间14；35起飞.pdf','方案.pdf，，']
        data={fields['documentTitle']:'合成报告',fields['bodyRichText']:'正文正常。',fields['attachments']:[{'name':x,'url':'https://example.com/ignored('} for x in names]}
        p=payload()
        core.apply_source_form_data(p,data,fields,prefer_live=True)
        self.assertEqual(core.authored_attachment_titles(p),names)
        self.assertEqual(len(punc(p)),2)
        text=core.build_ai_input_text(p)
        for name in names:self.assertIn(name,text)
        self.assertNotIn('example.com/ignored',text)

    def test_blank_body_still_checks_authored_title_and_attachments(self):
        p=payload('',documentTitle='合成标题（',attachmentTitles=['附件）.pdf'])
        parsed=core.build_no_text_body_review_result()
        core.apply_deterministic_reviews(p,parsed)
        self.assertEqual((parsed['redCount'],parsed['yellowCount']),(0,0))
        self.assertEqual(parsed['reviewConclusion'],core.NO_TEXT_BODY_REVIEW_CONCLUSION)
        self.assertIn('没有文字性的正文',parsed['riskSummary'])

    def test_blank_body_without_punctuation_preserves_original_outcome(self):
        parsed=core.build_no_text_body_review_result()
        core.apply_deterministic_reviews(payload(''),parsed)
        self.assertEqual(parsed['reviewConclusion'],core.NO_TEXT_BODY_REVIEW_CONCLUSION)

    def test_source_form_projection_retains_all_rows_and_raw_symbols(self):
        details=punc(payload('提交，，\n补充（材料\n下午14；35起飞。'))
        central=core.build_record_detail_rows(details,core.REVIEW_RECORD_FIELDS)
        source_fields=core.FORM_FIELD_MAPS[next(iter(core.FORM_FIELD_MAPS))]
        rows=core.build_source_detail_rows_from_review_record_rows(central,source_fields)
        self.assertEqual(len(rows),2)
        self.assertEqual([r[source_fields['detailOriginalSnippet']] for r in rows],[d['originalSnippet'] for d in details])
        self.assertEqual({r[source_fields['detailRiskLevel']] for r in rows},{core.formatRiskLevel('黄色预警')})

    def test_generic_model_title_with_punctuation_description_is_yellow(self):
        d={'issueTitle':'文字格式不规范','rule':'K4 标点与文字表述规范','originalSnippet':'请核对，，相关事项','location':'正文','description':'重复逗号。','suggestion':'删除一个。','riskLevel':'红色风险','handleType':'修改后再提交'}
        parsed=review(payload('请核对，，相关事项'),[d])
        self.assertEqual((parsed['redCount'],parsed['yellowCount']),(0,1))

    def test_model_f4_pure_punctuation_does_not_cause_return(self):
        d={'issueTitle':'正文括号不配对','rule':'F4 正文章节层级与段落格式规范','originalSnippet':'补充说明（相关事项','location':'正文','description':'括号缺失。','suggestion':'补齐括号。','riskLevel':'红色风险','handleType':'修改后再提交'}
        parsed=review(payload('补充说明（相关事项'),[d])
        self.assertEqual((parsed['redCount'],parsed['yellowCount']),(0,0))

# At least 100 independent positive/negative samples, including all time ranges,
# numeral/code exclusions and legal punctuation combinations.
SAMPLES=[]
for hour in range(24):
    SAMPLES += [(f'下午{hour:02d}；35起飞。',1),(f'时间{hour:02d}:35，正常起飞。',0)]
for sep in ('；',';',',','，','、','::','：：'):
    SAMPLES += [(f'定于14{sep}35召开会议。',1),(f'编号A14{sep}35，共两个项目。',0)]
for opener,closer in [('（','）'),('(',')'),('【','】'),('[',']'),('《','》'),('〈','〉'),('“','”'),('‘','’'),('「','」'),('『','』')]:
    SAMPLES += [(f'说明{opener}补充内容{closer}。',0),(f'说明{opener}补充内容。',0),(f'补充内容{closer}。',0)]
for mark in ('，','。','、','；','：'):
    SAMPLES += [('请核对'+mark+'相关事项。',0),('请核对'+mark*2+'相关事项。',1)]
SAMPLES += [
 ('访问（https://example.com/path）后提交。',0),('访问(https://example.com/path)后提交。',0),
 ('网址https://example.com/a?q=(x)，请核对，，相关事项。',1),
 ('他说：“第一段。\n“第二段。”',0),('他说：“第一段。\n第二段。”',0),('说明（第一段\n第二段）。',0),
 ('真的吗？！太好了！！！',0),('他想了想……随后说——可以。',0),('网址https://example.com/a?q=(x)',0),
 ('邮箱test+tag@example.com',0),('金额1,000.50元，比例1:2。',0),('型号CZ87，版本v1.2.3。',0),
 ('代码`print("(,,")`说明正常。',0),('示例符号“，，”仅作为展示。',0),('数据范围[0,1)，有效。',0),
 ('1) 第一项\n2) 第二项',0),('尺寸12"显示器。',0),('时间24；35起飞。',0),('时间14；65起飞。',0),
 ('清单14；35；56共三项。',0),('报告标题',0),('报告(v1.2).docx',0),('他说"确认事项"后提交。',0),
 ('他说"确认事项后提交。',0),('完成报销，，并提交审批。',1)]
def sample_test(text,count):
    def test(self):self.assertEqual(len(punc(payload(text))),count,text)
    return test
for index,(text,count) in enumerate(SAMPLES):setattr(PunctuationTests,f'test_sample_{index:03}',sample_test(text,count))

if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(PunctuationTests)
    for name,relative in [('flow','flow_snapshot_v162/tests/test_completion_evidence.py'),('source','source_boundary_v160/tests/test_source_boundary.py'),('table','table_structure_v159/tests/test_table_structure.py')]:
        spec=importlib.util.spec_from_file_location(name,BASE.parent/relative)
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        assert mod.core is core
        suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(mod))
        if name=='flow':suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(mod.worker.FlowSnapshotTests))
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
