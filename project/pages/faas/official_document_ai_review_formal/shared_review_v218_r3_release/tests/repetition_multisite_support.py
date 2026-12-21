"""Multi-occurrence expectations are test-only and never sent to the model."""
import copy,json
from pathlib import Path
import review_core as c
import repetition_semantics as s
import repeated_text as r
from repetition_regression_support import payload,bind
CORPUS=Path(__file__).with_name('repetition_multisite_cases.json')

def cases():
    return json.loads(CORPUS.read_text(encoding='utf-8'))['cases']

def candidates(p,case):
    items,complete=c.repeated_text_candidates(p)
    assert complete and len(items)==len(case['expectedOccurrences']),(case['id'],items)
    assert [x['token'] for x in items]==[x['token'] for x in case['expectedOccurrences']]
    assert len({x['id'] for x in items})==len(items)
    assert all(x['originalSentence']==case['text'] for x in items)
    return items

def expected_sentence(item,expectation):
    text=item['originalSentence']
    return text[:item['candidateStart']]+expectation['replacement']+text[item['candidateEnd']:]

def validate(case,p,items,state):
    authored={k:copy.deepcopy(p.get(k)) for k in ('documentTitle','bodyText','_bodyRichText','attachmentTitles')}
    state=bind(p,state)
    expect={item['id']:e['decision'] for item,e in zip(items,case['expectedOccurrences'])}
    assert state['complete'],(case['id'],'incomplete',state)
    assert s.verified_verdicts(state,state['sha256'])==expect,(case['id'],state)
    errors=[item for item,e in zip(items,case['expectedOccurrences']) if e['decision']=='error']
    for item,e in zip(items,case['expectedOccurrences']):
        if e['decision']=='error':
            assert state['assessments'][item['id']]['audit']['correctedSentence']==expected_sentence(item,e)
    for rule in ('K4 标点与文字表述规范','W5 错别字、漏字、多字'):
        claims=[dict(issueTitle='重复字错误',riskLevel='红色风险',rule=rule,location=x['location'],sourceRef=x['sourceRef'],
            originalSnippet=x['context'],description='重复输入了文字',suggestion='删除重复字',handleType='修改后再提交') for x in items]
        out=dict(parseSuccess=True,details=claims)
        c.apply_final_source_boundary(p,out)
        assert not out.get('repeatedTextIncomplete')
        assert out['redCount']==0
        assert len(out['details'])==len(errors),(case['id'],out,errors)
        assert out['yellowCount']==len(errors),(case['id'],out)
        assert {x['location'] for x in out['details']}=={x['location'] for x in errors},(case['id'],out)
        assert c.decide_route(out['redCount'],out['reviewConclusion'])=='pass_to_review'
        rows=c.build_record_detail_rows(out['details'],c.REVIEW_RECORD_FIELDS)
        assert len(c.deduplicate_review_detail_rows(rows,c.REVIEW_RECORD_FIELDS))==len(errors)
    old=c.build_record_detail_rows(r.findings(items,{x['id']:'error' for x in items}),c.REVIEW_RECORD_FIELDS)
    normal_indexes={i for i,e in enumerate(case['expectedOccurrences']) if e['decision']=='valid'}
    assert c.normal_repeated_text_history(old,c.REVIEW_RECORD_FIELDS,p)==normal_indexes
    assert {k:p.get(k) for k in authored}==authored
    return dict(id=case['id'],sourcePreserved=True,occurrences=len(items),normal=len(items)-len(errors),
        redCount=0,yellowCount=len(errors),locations=[x['location'] for x in items])
