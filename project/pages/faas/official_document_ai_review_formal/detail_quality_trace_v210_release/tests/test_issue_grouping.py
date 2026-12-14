import copy
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
os.environ.update(YIDA_ENV_PROFILE='formal',YIDA_RUNTIME_CONFIG_PATH=str(BASE/'formal-runtime-config.json'),YIDA_WRITE_ENABLED='false')
import review_core as c
import issue_grouping as g

def item(**kw):
    d=dict(issueTitle='正文存在手工落款',rule='F2 要素完整性',riskLevel='红色风险',
           description='正文存在审批落款。',suggestion='删除正文中的审批落款。',handleType='修改后再提交',
           location='正文内容块B4',originalSnippet='批准：张三')
    d.update(kw)
    return d

def pair():return [item(),item(location='正文内容块B5',originalSnippet='审核：李四')]
def parsed(details):
    r={'parseSuccess':True,'details':copy.deepcopy(details)}
    c.refresh_parsed_review_counts(r)
    return r

class GroupingTests(unittest.TestCase):
    def test_one_problem_two_evidence_locations(self):
        r=parsed(pair());atoms=c.apply_issue_group_presentation(r)
        self.assertEqual(len(atoms),2);self.assertEqual(len(r['details']),1)
        self.assertEqual(r['redCount'],1);self.assertEqual(r['aiRiskDetailCount'],1)
        self.assertIn('共发现1项',r['riskSummary']);self.assertEqual(r['reviewConclusion'],'建议退回修改')
        self.assertEqual(r['details'][0]['issueTitle'],'正文存在手工落款（2处）')
        self.assertIn('张三',r['details'][0]['originalSnippet']);self.assertIn('李四',r['details'][0]['originalSnippet'])

    def test_input_unchanged_and_atomic_refs_preserved(self):
        ds=pair();ds[0]['sourceRef']={'sourceId':'body','start':3}
        before=copy.deepcopy(ds);out=g.group_details(ds)
        self.assertEqual(ds,before);self.assertNotIn('sourceRef',out[0]);self.assertEqual(g.atoms(out),ds)

    def test_same_rule_different_problem_stays_separate(self):
        ds=pair()+[item(issueTitle='正文重复录入标题',description='正文重复标题。',suggestion='删除正文标题。')]
        r=parsed(ds);c.apply_issue_group_presentation(r)
        self.assertEqual(len(r['details']),2);self.assertEqual(r['redCount'],2)

    def test_same_title_different_correction_stays_separate(self):
        self.assertEqual(len(g.group_details([item(),item(suggestion='补充审批人。')])),2)

    def test_different_severity_not_silently_downgraded(self):
        self.assertEqual(len(g.group_details([item(),item(riskLevel='黄色预警')])),2)

    def test_different_handle_and_rule_stays_separate(self):
        for change in ({'handleType':'人工确认'},{'rule':'F3 文件标识'}):
            self.assertEqual(len(g.group_details([item(),item(**change)])),2)

    def test_missing_semantics_not_merged(self):
        self.assertEqual(len(g.group_details([item(suggestion=''),item(suggestion='',location='B6')])),2)

    def test_same_punctuation_same_fix_grouped(self):
        ds=[item(issueTitle='标点符号重复',rule='K4 标点与文字表述规范',riskLevel='黄色预警',
                 description='同一位置连续重复了点号。',suggestion='将“。。”改为“。”。',handleType='人工确认',
                 location='正文第{}行'.format(i),originalSnippet='提交材料。。') for i in (1,2)]
        r=parsed(ds);c.apply_issue_group_presentation(r)
        self.assertEqual(r['yellowCount'],1);self.assertEqual(c.decide_route(r['redCount'],r['reviewConclusion']),'pass_to_review')

    def test_same_punctuation_different_replacement_not_grouped(self):
        self.assertEqual(len(g.group_details([item(suggestion='将“。。”改为“。”'),item(suggestion='将“，，”改为“，”')])),2)

    def test_multiple_original_quotes_are_not_truncated(self):
        ds=[item(location='B'+str(i),originalSnippet='第'+str(i)+'处'+('甲'*45)) for i in range(8)]
        grouped=g.group_details(ds);fields=c.REVIEW_RECORD_FIELDS
        rows=c.build_record_detail_rows(grouped,fields)
        self.assertGreater(len(rows[0][fields['detailOriginalSnippet']]),60)
        expanded=g.expand_rows(rows,fields,c.simple_text_value)
        self.assertEqual(len(expanded),8)
        self.assertEqual([r[fields['detailOriginalSnippet']] for r in expanded],[d['originalSnippet'] for d in ds])
        source=c.build_source_detail_rows_from_review_record_rows(rows,fields)
        self.assertEqual(source[0][fields['detailOriginalSnippet']],rows[0][fields['detailOriginalSnippet']])

    def test_multiline_quote_roundtrip(self):
        ds=[item(originalSnippet='批准：张三\n审核：李四'),item(location='B8',originalSnippet='拟制：王五')]
        fields=c.REVIEW_RECORD_FIELDS
        rows=c.build_record_detail_rows(g.group_details(ds),fields)
        self.assertEqual([x[fields['detailOriginalSnippet']] for x in g.expand_rows(rows,fields,c.simple_text_value)],[x['originalSnippet'] for x in ds])

    def test_identical_position_deduplicated_but_distinct_positions_remain(self):
        ds=pair();out=g.group_details(ds+[ds[0]])
        self.assertEqual(len(g.atoms(out)),2)
        self.assertEqual(len(g.atoms(g.group_details([item(),item(location='B7')]))),2)

    def test_projection_is_idempotent(self):
        r=parsed(pair());c.apply_issue_group_presentation(r);first=copy.deepcopy(r)
        c.apply_issue_group_presentation(r);self.assertEqual(r,first)

    def test_partial_fix_retains_only_remaining_location(self):
        f=c.REVIEW_RECORD_FIELDS;old=c.build_record_detail_rows(pair(),f)
        old[0][f['detailResolved']]='是'
        rows=g.group_rows(old,f,c.simple_text_value)
        self.assertEqual(len(rows),1);self.assertEqual(rows[0][f['detailResolved']],'否')
        self.assertEqual(rows[0][f['detailOriginalSnippet']],'审核：李四')

    def test_all_fixed_one_resolved_group(self):
        f=c.REVIEW_RECORD_FIELDS;old=c.build_record_detail_rows(pair(),f)
        for row in old:row[f['detailResolved']]='是'
        rows=g.group_rows(old,f,c.simple_text_value)
        self.assertEqual(len(rows),1);self.assertEqual(rows[0][f['detailResolved']],'是')

    def test_historical_record_preserves_both_original_quotes_after_partial_fix(self):
        f=c.REVIEW_RECORD_FIELDS;old=c.build_record_detail_rows(pair(),f)
        old[0][f['detailResolved']]='是'
        rows=g.group_rows(old,f,c.simple_text_value,active_only=False)
        self.assertEqual(len(rows),1);self.assertEqual(rows[0][f['detailResolved']],'否')
        self.assertIn('张三',rows[0][f['detailOriginalSnippet']]);self.assertIn('李四',rows[0][f['detailOriginalSnippet']])

    def test_different_resolved_issue_not_swallowed(self):
        f=c.REVIEW_RECORD_FIELDS;ds=pair()+[item(issueTitle='正文重复标题',description='重复标题。',suggestion='删除标题。')]
        rows=c.build_record_detail_rows(ds,f);rows[-1][f['detailResolved']]='是'
        result=g.group_rows(rows,f,c.simple_text_value)
        self.assertEqual(len(result),2);self.assertEqual(result[-1][f['detailResolved']],'是')

    def test_pending_warning_and_route_are_preserved(self):
        r=parsed(pair());r['detailQualityPendingCount']=1;r['detailQualityPendingLocations']=['正文另处']
        c.refresh_parsed_review_counts(r);c.apply_issue_group_presentation(r)
        self.assertIn('尚不能确认',r['riskSummary']);self.assertIn('正文另处',r['riskSummary'])
        self.assertEqual(r['redCount'],1)

    def test_incomplete_repetition_warning_preserved(self):
        r=parsed(pair());r['riskSummary']+=' 重复文字专项检查未完成。'
        c.apply_issue_group_presentation(r);self.assertIn('专项检查未完成',r['riskSummary'])

    def test_malformed_group_encoding_not_split(self):
        f=c.REVIEW_RECORD_FIELDS;rows=c.build_record_detail_rows([item(issueTitle='正文存在手工落款（2处）',location='[1] B4',originalSnippet='[1] 张三')],f)
        self.assertEqual(len(g.expand_rows(rows,f,c.simple_text_value)),1)

    def test_current_source_and_record_projection_match(self):
        f=c.REVIEW_RECORD_FIELDS;details=g.group_details(pair())
        source=c.build_source_detail_rows(details,f);record=c.build_record_detail_rows(details,f)
        self.assertEqual(source,record)

    def test_history_expansion_keeps_partial_signature_unresolved(self):
        f=c.REVIEW_RECORD_FIELDS;old=c.build_record_detail_rows(g.group_details(pair()),f)
        old=g.expand_rows(old,f,c.simple_text_value)
        current=c.build_record_detail_rows([pair()[1]],f)
        p={'mode':'trial','documentType':'通知','documentTitle':'材料通知','bodyText':'业务内容。\n审核：李四','attachmentTitles':[]}
        self.assertEqual(c.unmatched_f2_historical_rows(old,current,f,p),{0})

    def test_empty_result_not_invented(self):
        r=parsed([]);c.apply_issue_group_presentation(r);self.assertEqual(r['details'],[]);self.assertEqual(r['redCount'],0)

    def test_rephrased_same_evidence_not_resolved_by_history(self):
        f=c.REVIEW_RECORD_FIELDS;form=next(iter(c.FORM_SOURCE_FIELDS))
        old=c.build_record_detail_rows([item(rule='F3 文件标识',issueTitle='缺少密级标识',description='密级标识不完整。')],f)
        current=c.build_record_detail_rows([item(rule='F3 文件标识',issueTitle='密级标识缺失',description='原文缺少密级标识。')],f)
        record={'formInstId':'OLD','formData':{f['sourceFormUuid']:form,f['sourceInstanceId']:'SOURCE',f['reviewStatus']:'审查完成',f['detailTable']:old}}
        with patch.dict(os.environ,{'YIDA_WRITE_USER_ID':'test-writer'}),patch.object(c,'dingtalk_yida_write_openapi_context',return_value=('app','user','fake','fake')),patch.object(c,'fetch_dingtalk_yida_form_instance_ids_by_search',return_value={'data':['OLD']}),patch.object(c,'extract_form_instance_ids_from_response',return_value=['OLD']),patch.object(c,'fetch_dingtalk_yida_form_instances_by_ids',return_value=[record]),patch.object(c,'update_review_record_detail_subtable') as write:
            c.reconcile_historical_review_detail_resolution({'sourceFormUuid':form,'sourceFormInstId':'SOURCE'},{'F3'},'CURRENT',current)
        self.assertEqual(len(write.call_args_list),1)
        self.assertEqual(write.call_args.args[1],'CURRENT')
        self.assertEqual([row[f['detailResolved']] for row in write.call_args.args[2]],
                         ['本轮检出','本轮仍检出'])
        self.assertEqual(old[0][f['detailResolved']],'否')

    def test_health(self):self.assertTrue(g.health()['selfTestPassed'])

    def test_w5_repeated_punctuation_is_covered_by_same_canonical_evidence(self):
        p={'mode':'trial','documentType':'通知','documentTitle':'材料通知','bodyText':'完成核查。。继续归档。','attachmentTitles':[]}
        d=item(rule='W5 错别字与文字准确性',issueTitle='正文存在连续重复标点',riskLevel='黄色预警',
               originalSnippet='完成核查。。',location='正文第1行',description='原文存在连续两个句号。',suggestion='删除多余句号。',handleType='人工确认')
        r=parsed([d]);c.apply_final_source_boundary(p,r);c.apply_issue_group_presentation(r)
        self.assertEqual(len(r['details']),1);self.assertEqual(r['yellowCount'],1)
        self.assertEqual(r['details'][0]['rule'],'K4 标点与文字表述规范')
        self.assertEqual(r['detailQualityPendingCount'],0)

    def test_real_w5_typo_sharing_punctuation_quote_not_collapsed(self):
        d=item(rule='W5',issueTitle='存在错别字',description='存在错别字和连续标点。',originalSnippet='请安时提交。。')
        self.assertIsNone(g.repeated_punctuation_alias(d))

    def test_other_source_punctuation_not_collapsed(self):
        d=item(rule='W5',issueTitle='重复句号',description='连续两个句号。',originalSnippet='归档。。',location='公文标题')
        canonical=dict(g.repeated_punctuation_alias(d),location='正文第1行')
        self.assertFalse(g.covered_punctuation_duplicate(d,[canonical]))

    def test_mixed_punctuation_corrections_not_guessed(self):
        d=item(issueTitle='重复标点',description='连续多个标点。',originalSnippet='完成，，归档。。')
        self.assertIsNone(g.repeated_punctuation_alias(d))

    def test_resolved_moved_quote_shown_once_with_all_coordinates(self):
        f=c.REVIEW_RECORD_FIELDS;rows=c.build_record_detail_rows([item(),item(location='正文内容块B6')],f)
        for row in rows:row[f['detailResolved']]='是'
        result=g.group_rows(rows,f,c.simple_text_value)
        self.assertEqual(len(result),1);self.assertEqual(result[0][f['detailOriginalSnippet']],'批准：张三')
        self.assertIn('B4',result[0][f['detailLocation']]);self.assertIn('B6',result[0][f['detailLocation']])

    def test_legacy_w5_and_canonical_history_group_without_changing_old_record(self):
        f=c.REVIEW_RECORD_FIELDS;d=item(rule='W5 错别字与文字准确性',issueTitle='正文存在连续重复标点',riskLevel='黄色预警',
          originalSnippet='完成核查。。',location='正文第1行',description='原文存在连续两个句号。',suggestion='删除多余句号。',handleType='人工确认')
        canonical=dict(g.repeated_punctuation_alias(d),originalSnippet='完成核查。。继续归档。',location='正文第1行第5字')
        rows=c.build_record_detail_rows([d,canonical],f)
        for row in rows:row[f['detailResolved']]='是'
        self.assertEqual(len(g.group_rows(rows,f,c.simple_text_value)),1)
        self.assertEqual(len(g.group_rows(rows,f,c.simple_text_value,active_only=False)),2)

if __name__=='__main__':unittest.main()
