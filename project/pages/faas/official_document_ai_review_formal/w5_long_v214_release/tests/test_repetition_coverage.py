import copy
import json
import unittest
from pathlib import Path
from test_repeated_text import c, r, sf, payload
import repetition_semantics as s


class CoverageTests(unittest.TestCase):
    def test_table_whitespace_alignment_keeps_exact_original_offsets(self):
        p=payload('<p>事项说明</p><table><tr><td>确认人员</td><td>情况</td></tr>'
                  '<tr><td>谢艳/徐徐&nbsp;  \n 李娜</td><td>这件事情已经结结束。</td></tr>'
                  '<tr><td>批准：  \u00a0 张三\n审核： 李四</td><td>已完成</td></tr></table>')
        items,complete=c.repeated_text_candidates(p)
        self.assertTrue(complete);self.assertEqual([x['token'] for x in items],['徐徐','结结'])
        snap=c.review_source_snapshot(p)
        for item in items:
            ref=item['sourceRef'];record=next(x for x in snap['records'] if x['sourceId']==ref['sourceId'])
            self.assertEqual(record['text'][ref['start']:ref['end']],item['token'])
        self.assertEqual(items[0]['semanticContext']['columnFirstNonemptyText'],'确认人员')

    def test_blank_first_row_does_not_hide_authored_column_context(self):
        p=payload('<table><tr><td>模块</td><td>&nbsp;</td></tr>'
                  '<tr><td>编号</td><td>确认人员</td></tr><tr><td>01</td><td>谢艳/徐徐</td></tr></table>')
        items,complete=c.repeated_text_candidates(p)
        self.assertTrue(complete)
        self.assertEqual(items[0]['semanticContext'],{'columnFirstNonemptyText':'确认人员'})

    def test_marked_variants_preserve_every_remaining_character(self):
        items,_=c.repeated_text_candidates(payload('域名续费费费用'))
        variants=s.comparison_variants(items[0])
        self.assertEqual([v['markedSentence'] for v in variants],
                         ['域名续费[1]费[2]费[3]用','域名续费[1]费[2]用','域名续费[1]用'])
        self.assertEqual([v['sentence'] for v in variants],['域名续费费费用','域名续费费用','域名续费用'])

    def test_alignment_does_not_join_spaces_newlines_or_cells(self):
        for body in ['<p>结 结束</p>','<p>结<br/>结束</p>',
                     '<table><tr><td>结</td><td>结束</td></tr></table>']:
            items,complete=c.repeated_text_candidates(payload(body))
            self.assertTrue(complete);self.assertEqual(items,[])

    def test_unmapped_nonwhitespace_fails_closed(self):
        p=payload('<p>事项已经结结束。</p>')
        snapshot=c.review_source_snapshot(p)
        structure=copy.deepcopy(c.source_document_blocks(p))
        structure['blocks'][0]['text']='事项已经结束。'
        self.assertFalse(r.candidates(snapshot,structure)[1])

    def test_same_text_different_authored_headers_never_shares_semantic_proof(self):
        a=c.repeated_text_candidates(payload('谢艳/徐徐'))[0][0]
        b=copy.deepcopy(a);b['id']='different'
        a['semanticContext']={'columnFirstNonemptyText':'确认人员'}
        b['semanticContext']={'columnFirstNonemptyText':'执行情况'}
        seen=[]
        def call(prompt,suffix):
            data=json.loads(prompt.splitlines()[-1]);seen.append(data)
            return json.dumps({'repetitionChecks':[sf.model_row(x,'valid') for x in data]})
        state=s.judge([a,b],call,10000)
        self.assertTrue(state['complete']);self.assertEqual(len(seen),4)

    def test_shared_error_proof_retains_each_exact_location(self):
        p=payload('<table><tr><td>情况</td></tr>'+''.join(
            '<tr><td>这件事情已经结结束。</td></tr>' for _ in range(20))+'</table>')
        items,complete=c.repeated_text_candidates(p);self.assertTrue(complete)
        def call(prompt,suffix):
            return json.dumps({'repetitionChecks':[sf.model_row(x,'error') for x in json.loads(prompt.splitlines()[-1])]})
        state=s.judge(items,call,10000);state['sha256']=c.review_source_snapshot(p)['sha256']
        self.assertTrue(state['complete']);self.assertEqual(state['calls'],3)
        ds=r.findings(s.corrected_candidates(items,state,state['sha256']),state['verdicts'])
        self.assertEqual(len(ds),20);self.assertEqual(len({d['sourceRef']['start'] for d in ds}),20)
        self.assertTrue(all(d['riskLevel']=='黄色预警' for d in ds))

    def test_new_business_expressions_are_not_runtime_whitelist_or_prompt_examples(self):
        runtime='\n'.join((Path(c.__file__).parent/name).read_text(encoding='utf-8')
                          for name in ('repeated_text.py','repetition_semantics.py'))
        for expression in ('徐徐','综合合计','实施总结结论'):
            self.assertNotIn(expression,runtime)

    def test_invalid_ai_response_is_visible_and_never_complete(self):
        items,_=c.repeated_text_candidates(payload('这件事情已经结结束。'))
        state=s.judge(items,lambda *_:'{}',10000)
        self.assertFalse(state['complete'])
        self.assertEqual(state['failures'][0]['reason'],'semantic_response_missing_repetitionChecks')


if __name__=='__main__':unittest.main()
