import copy,json,unittest
from unittest.mock import patch
from test_repeated_text import payload,detail,c
import semantic_fixture as sf
import text_claims as t

class AtomicClaimsTests(unittest.TestCase):
    def run_case(self,body,ds,extra=None):
        p=payload(body);cs,_=c.repeated_text_candidates(p)
        vs={x['id']:('error' if x['token']=='结结' else 'valid') for x in cs}
        p['_repeatedTextState']=sf.state(p,vs)
        r=dict(parseSuccess=True,details=copy.deepcopy(ds))
        c.apply_final_source_boundary(p,r)
        def answer(prompt,**kw):
            b=json.loads(prompt.splitlines()[-1])['candidates']
            return json.dumps({'verdicts':[dict(id=x['id'],complete=True,claims=extra or
                [dict(kind='repetition',candidateId=z['id']) for z in cs] or [dict(kind='punctuation',punctuationId='0')]) for x in b]},ensure_ascii=False)
        with patch.object(c,'call_dingtalk_ai',side_effect=answer):c.repair_detail_quality_candidates(p,r)
        c.apply_final_source_boundary(p,r);c.apply_issue_group_presentation(r)
        return p,r

    def test_w3_normal_and_real_split(self):
        ds=[detail('按一供供方明细核对',rule='W3 术语精准度',issueTitle='错别字及漏字',
            description='一供供方存在重复字，结结束存在漏字。')]
        p,r=self.run_case('按一供供方明细核对，工作已经结结束。',ds)
        self.assertEqual(len(r['details']),1);self.assertEqual(r['yellowCount'],1)
        self.assertIn('结结',r['details'][0]['description']);self.assertNotIn('一供',r['details'][0]['suggestion'])
        self.assertEqual(r['detailQualityPendingCount'],0)

    def test_all_rule_ids_cannot_bypass(self):
        for rule in ('W3','W5','K4','P1','F1','X9'):
            with self.subTest(rule=rule):
                _,r=self.run_case('经经理层批准由一供供方办理。',[detail('经经理层',rule=rule)])
                self.assertEqual(r['details'],[]);self.assertEqual(r['detailQualityPendingCount'],0)

    def test_redundancy_claim_cannot_bypass_normal_word_semantics(self):
        _,r=self.run_case('一供供方提交材料。',[detail('一供供方',rule='W4 表述精炼度',issueTitle='正文存在词语堆砌冗余',
            description='正文中一供供方存在词语重复堆砌，属于表述冗余。',suggestion='建议精简为一供方。')])
        self.assertEqual(r['details'],[]);self.assertEqual(r['detailQualityPendingCount'],0)

    def test_normal_role_relabelled_external_entity_requires_semantic_evidence(self):
        _,r=self.run_case('一供供方提交材料。',[detail('一供供方',rule='K4',issueTitle='外部单位简称未定义全称',
            description='使用一供指代外部单位但未提供对应全称。',suggestion='补充完整单位名称。')])
        self.assertEqual(r['details'],[]);self.assertEqual(r['detailQualityPendingCount'],0)
        row=dict(first=dict(variantChecks=[dict(variantId='original',reason='这是角色名称',unitUses=[dict(phrase='一供',meaning='供货资格')])]))
        self.assertEqual(t.normal_proof('x',{'x':'valid'},{'x':row})['unitUses'][0]['meaning'],'供货资格')
        self.assertIsNone(t.normal_proof('x',{'x':'uncertain'},{'x':row}))

    def test_wording_repair_cannot_introduce_unreviewed_repetition_claim(self):
        p=payload('一供供方提交材料。');cs,_=c.repeated_text_candidates(p)
        p['_repeatedTextState']=sf.state(p,{x['id']:'valid' for x in cs})
        d=detail('一供供方',rule='W4',issueTitle='证据表述不清',description='此处需要结合上下文核实。')
        snap,state=c.detail_quality_state(p);candidate=c.detail_quality.candidate(d,[],snap)
        state['pending'][candidate['id']]=candidate;r=dict(parseSuccess=True,details=[]);calls=[]
        def answer(prompt,**kw):
            b=json.loads(prompt.splitlines()[-1])['candidates'];calls.append(prompt)
            if len(calls)==1:
                return json.dumps(dict(verdicts=[dict(id=b[0]['id'],decision='confirmed',reasonCode='defect_confirmed',reason='说明已明确',detail=dict(issueTitle='词语重复',description='供字重复录入。',suggestion='删除重复的供字。'))]))
            return json.dumps(dict(verdicts=[dict(id=b[0]['id'],complete=True,claims=[dict(kind='repetition',candidateId=cs[0]['id'])])]))
        with patch.object(c,'call_dingtalk_ai',side_effect=answer):c.repair_detail_quality_candidates(p,r)
        self.assertEqual(len(calls),2);self.assertFalse(r['details']);self.assertEqual(r['detailQualityPendingCount'],0)

    def test_rule_number_dispute_requires_independent_source_proof(self):
        p=payload('资料已核对。');d=detail('资料已核对。',rule='L4',issueTitle='标题与正文不一致',description='标题与正文核心事项不一致。')
        snap,state=c.detail_quality_state(p);candidate=c.detail_quality.candidate(d,[],snap);state['pending'][candidate['id']]=candidate
        r=dict(parseSuccess=True,details=[]);calls=[]
        def answer(prompt,**kw):
            calls.append(prompt)
            reason='规则编号不匹配，但标题和正文一致。' if len(calls)==1 else '标题和正文均指向资料核对，同一事项，没有核心事项冲突。'
            ident=json.loads(prompt.splitlines()[-1])['candidates'][0]['id']
            return json.dumps(dict(verdicts=[dict(id=ident,decision='not_applicable',reasonCode='rule_mapping_conflict' if len(calls)==1 else 'candidate_disproved',reason=reason,detail={})]))
        with patch.object(c,'call_dingtalk_ai',side_effect=answer):c.repair_detail_quality_candidates(p,r)
        self.assertEqual(len(calls),2);self.assertEqual(r['detailQualityPendingCount'],0);self.assertFalse(r['details'])

    def test_mixed_punctuation_w5_k4(self):
        _,r=self.run_case('请核对，，数据。\n请确认，，结果。',[detail('请核对，，数据。\n请确认，，结果。',rule='W5',
            issueTitle='普通错别字及标点错误',description='两处连续逗号。')])
        self.assertEqual(len(r['details']),1);self.assertEqual(r['yellowCount'],1)
        self.assertIn('2处',r['details'][0]['issueTitle'])

    def test_date_rule_alias_with_no_repeated_letters_is_adjudicated(self):
        _,r=self.run_case('下午14；35起飞。',[detail('下午14；35起飞。',rule='K2 日期格式统一',
            issueTitle='日期时间格式不规范',description='原文使用分号分隔时分，且采用24小时写法。',suggestion='修改时间格式。')])
        self.assertEqual(len(r['details']),1)
        self.assertEqual(r['details'][0]['issueTitle'],'时间分隔符误用')
        self.assertEqual(r['detailQualityPendingCount'],0)

    def test_same_sentence_many_positions_and_table(self):
        body='<table><tr><td> 经经理层一供供方，已经结结束，，又已经结结束。 </td><td>总装装配</td></tr></table><p>工程技术部部长</p>'
        _,r=self.run_case(body,[detail('经经理层一供供方',rule='W3',description='多处重复字和连续逗号。')])
        atoms=c.issue_grouping.atoms(r['details'])
        self.assertEqual(sum('重复字' in x['issueTitle'] for x in atoms),2)
        self.assertEqual(sum(c.punctuation_review.is_detail(x) for x in atoms),1)
        self.assertEqual(r['detailQualityPendingCount'],0)

    def test_incomplete_never_error_or_return(self):
        p=payload('一供供方');r=dict(parseSuccess=True,details=[detail('一供供方',rule='W3')])
        c.apply_final_source_boundary(p,r)
        with patch.object(c,'call_dingtalk_ai',return_value='{}'):c.repair_detail_quality_candidates(p,r)
        c.apply_final_source_boundary(p,r)
        self.assertFalse(r['details']);self.assertGreater(r['detailQualityPendingCount'],0)
        self.assertEqual(c.decide_route(r['redCount'],r['reviewConclusion']),'pass_to_review')

    def test_wrong_candidate_id_repaired_without_rechecking_completed_claims(self):
        p=payload('一供供方，工作已经结结束。');cs,_=c.repeated_text_candidates(p)
        p['_repeatedTextState']=sf.state(p,{x['id']:('valid' if x['token']=='供供' else 'error') for x in cs})
        r=dict(parseSuccess=True,details=[detail('一供供方',rule='W3'),detail('工作已经结结束。',rule='W5')])
        c.apply_final_source_boundary(p,r);seen=[]
        def answer(prompt,**kw):
            b=json.loads(prompt.splitlines()[-1])['candidates'];seen.append([x['id'] for x in b])
            return json.dumps(dict(verdicts=[dict(id=x['id'],complete=True,claims=[dict(kind='repetition',candidateId=(x['id'] if len(seen)==1 and i==0 else cs[0]['id']))]) for i,x in enumerate(b)]))
        with patch.object(c,'call_dingtalk_ai',side_effect=answer):c.repair_detail_quality_candidates(p,r)
        self.assertEqual(len(seen),2);self.assertEqual(len(seen[1]),1)
        c.apply_final_source_boundary(p,r)
        self.assertEqual(r['detailQualityPendingCount'],0);self.assertEqual(len(r['details']),1)

    def test_failed_protocol_repair_keeps_verified_entries(self):
        p=payload('一供供方，经经理层确认。');cs,_=c.repeated_text_candidates(p)
        p['_repeatedTextState']=sf.state(p,{x['id']:'valid' for x in cs})
        r=dict(parseSuccess=True,details=[detail('一供供方',rule='W3'),detail('经经理层',rule='W5')])
        c.apply_final_source_boundary(p,r);seen=[]
        def answer(prompt,**kw):
            if seen:raise RuntimeError('transport unavailable')
            b=json.loads(prompt.splitlines()[-1])['candidates'];seen.extend(b)
            return json.dumps(dict(verdicts=[dict(id=b[0]['id'],complete=True,claims=[dict(kind='normal',reason='表达正常')])]))
        with patch.object(c,'call_dingtalk_ai',side_effect=answer):c.repair_detail_quality_candidates(p,r)
        self.assertEqual(len(p['_detailQualityState']['pending']),1)
        self.assertIn(seen[0]['id'],p['_detailQualityState']['checked'])

    def test_unrelated_typo_survives_mixed_claim(self):
        atom=dict(kind='other',sourceId='body',exactQuote='报吿已完成',occurrence=1,replacement='报告已完成',
                  issueTitle='文字录入错误',description='报吿中的吿字使用错误。',suggestion='将报吿改为报告。')
        _,r=self.run_case('一供供方的报吿已完成，已经结结束。',[detail('一供供方的报吿已完成',rule='W3',description='重复字及错别字。')],
                         [dict(kind='normal',reason='一供与供方衔接正常'),atom])
        self.assertEqual(len(r['details']),2);self.assertTrue(any('报吿' in x['description'] for x in r['details']))

    def test_same_edit_different_rule_dedup_and_different_errors_keep(self):
        _,r=self.run_case('一供供方的报吿已完成。',[detail('一供供方的报吿已完成',rule=rule,description='重复字及错别字。') for rule in ('W3','W5')],
            [dict(kind='other',sourceId='body',exactQuote='报吿已完成',occurrence=1,replacement='报告已完成',issueTitle='错别字',description='报吿用字错误。',suggestion='将报吿改为报告。')])
        self.assertEqual(len(r['details']),1)

    def test_normal_cannot_be_relabelled_other(self):
        p=payload('一供供方');snap=c.review_source_snapshot(p);cs,_=c.repeated_text_candidates(p)
        atom=dict(sourceId='body',exactQuote='一供供方',occurrence=1,replacement='一供方',issueTitle='术语错误',description='称谓不准',suggestion='删除供')
        self.assertIsNone(t.other_detail(atom,detail(),snap,cs,[]))

    def test_missing_duplicate_foreign_ids_fail_closed(self):
        batch=[dict(id='a',detail=detail())];p=payload('一供供方');snap=c.review_source_snapshot(p)
        for entries in ([],[dict(id='a',complete=False,claims=[])],[dict(id='z',complete=True,claims=[])],
                        [dict(id='a',complete=True,claims=[dict(kind='normal',reason='正常')])]*2):
            self.assertEqual(t.decisions(json.dumps(dict(verdicts=entries)),batch,snap,[],{},[]),{})

    def test_source_drift_and_ambiguous_occurrence_rejected(self):
        p=payload('报吿');snap=c.review_source_snapshot(p)
        for quote,occ in [('不存在',1),('报吿',2),('报吿',True)]:
            self.assertIsNone(t.other_detail(dict(sourceId='body',exactQuote=quote,occurrence=occ,replacement='报告'),detail(),snap,[],[]))

    def test_distinct_edits_at_same_position_not_collapsed(self):
        self.assertEqual(len(t.deduplicate([dict(_textEditKey='a'),dict(_textEditKey='b'),dict(_textEditKey='a')])),2)

    def test_canonical_punctuation_relabelled_other_exact_edit_only(self):
        p=payload('下午14；35起飞。');snap=c.review_source_snapshot(p);ps=c.build_punctuation_details(p)
        claim=dict(sourceId='body',exactQuote='下午14；35起飞。',occurrence=1,replacement='下午14:35起飞。')
        self.assertTrue(t.covered_edit(claim,snap,ps))
        self.assertFalse(t.covered_edit(dict(claim,replacement='下午14:36起飞。'),snap,ps))
        self.assertFalse(t.covered_edit(dict(claim,occurrence=2),snap,ps))

    def test_normal_proof_wins_only_for_atomic_repetition_accusation(self):
        p=payload('经经理层确认，工作已经结结束。');cs,_=c.repeated_text_candidates(p);snap=c.review_source_snapshot(p)
        vs={x['id']:('valid' if x['token']=='经经' else 'error') for x in cs}
        atom=dict(sourceId='body',exactQuote='经经理层确认，',occurrence=1,replacement='经管理层确认，',description='多出一个经字，删除多余经字。')
        self.assertTrue(t.normal_repetition_accusation(atom,snap,cs,vs))
        self.assertFalse(t.normal_repetition_accusation(dict(atom,description='称谓与业务主体不一致'),snap,cs,vs))
        atom.update(exactQuote='工作已经结结束。',replacement='工作已经结束。')
        self.assertFalse(t.normal_repetition_accusation(atom,snap,cs,vs))

    def test_contradictory_semantic_proof_is_not_accepted(self):
        import repetition_semantics as s
        p=payload('经经理层确认。');item=c.repeated_text_candidates(p)[0][0]
        row=sf.model_row(dict(item,originalOnly=True),'error')
        row['variantChecks'][0]['reason']='因此应判定为acceptable=true。'
        self.assertIsNone(s.normalize_original(row,item))

    def test_missing_protocol_then_invalid_proof_has_bounded_evidence_repair(self):
        import repetition_semantics as s
        p=payload('工作已经结结束。');item=c.repeated_text_candidates(p)[0][0];calls=[]
        def answer(prompt,suffix):
            calls.append(suffix)
            if len(calls)==1:return '{}'
            rows=[sf.model_row(x,'error') for x in json.loads(prompt.splitlines()[-1])]
            if len(calls)==2:rows[0]['variantChecks'][0]['acceptable']=True
            return json.dumps(dict(repetitionChecks=rows))
        state=s.judge([item],answer,12000)
        self.assertEqual(state['verdicts'][item['id']],'error')
        self.assertTrue(any('evidence-repair' in x for x in calls))
        self.assertLessEqual(len(calls),5)

    def test_minimal_edit_conflict_requires_two_source_normal_proofs(self):
        import repetition_semantics as s
        p=payload('由一供供供方办理。');item=c.repeated_text_candidates(p)[0][0];calls=[]
        def answer(prompt,suffix):
            calls.append(suffix);items=json.loads(prompt.splitlines()[-1]);rows=[]
            for x in items:
                if suffix.startswith('disagreement-source') or (suffix.startswith('semantic-') and '-minimal-' in suffix):
                    row=sf.model_row(x,'valid')
                else:
                    row=sf.model_row(x,'error',x['editOptions'][-1]['editedSentence'] if 'editOptions' in x else None)
                if suffix.startswith('disagreement-minimal'):
                    for v in row['variantChecks']:
                        v.update(acceptable=False)
                        v['unitUses'][0]['role']='redundant'
                rows.append(row)
            return json.dumps(dict(repetitionChecks=rows))
        result=s.judge([item],answer,12000)
        self.assertEqual(result['verdicts'][item['id']],'error')
        self.assertEqual(result['assessments'][item['id']]['audit']['correctedSentence'],'由一供供方办理。')
        self.assertTrue(any(x.startswith('disagreement-source') for x in calls))

    def test_final_gate_reentrant_other_edit_dedup(self):
        atom=dict(kind='other',sourceId='body',exactQuote='报吿已完成',occurrence=1,replacement='报告已完成',
                  issueTitle='文字录入错误',description='报吿中的吿字使用错误。',suggestion='将报吿改为报告。')
        p,r=self.run_case('一供供方的报吿已完成。',[detail('一供供方的报吿已完成',rule='W3',description='重复字及错别字。')],[atom])
        c.apply_final_source_boundary(p,r);c.apply_final_source_boundary(p,r)
        self.assertEqual(len(r['details']),1);self.assertEqual(r['detailQualityPendingCount'],0)

    def test_model_multiedit_mixed_normal_true_error_resolves_per_position(self):
        p=payload('一供供方已经结结束，另一项已经结结束。');snap=c.review_source_snapshot(p);cs,_=c.repeated_text_candidates(p)
        vs={x['id']:('valid' if x['token']=='供供' else 'error') for x in cs}
        claim=dict(sourceId='body',exactQuote=p['bodyText'],replacement='一供方已经结束，另一项已经结束。',occurrence=1)
        self.assertTrue(t.covered_changes(claim,snap,cs,vs,[]))
        self.assertFalse(t.covered_changes(dict(claim,replacement='一供方已经结束，另一项已经完成。'),snap,cs,vs,[]))
        self.assertFalse(t.covered_changes(claim,snap,cs,{},[]))

    def test_no_new_lexical_allowlist(self):
        from pathlib import Path
        baseline=Path(c.__file__).parent.parent/'typo_w5_v187_name_boundary_v6_candidate/repeated_text.py'
        # Compare the entire unchanged candidate scanner, not only sample words.
        self.assertTrue(baseline.exists())
        self.assertEqual(baseline.read_bytes(),Path(c.__file__).with_name('repeated_text.py').read_bytes())

if __name__=='__main__':unittest.main()
