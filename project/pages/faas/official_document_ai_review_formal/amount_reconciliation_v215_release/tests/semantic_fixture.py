"""Explicit model decisions for downstream projection/history unit tests."""
import json
import repetition_semantics as s

def row(ident,decision='error',corrected=''):
    return dict(id=ident,decision=decision,reasonCode={'error':'accidental_duplicate','valid':'normal_expression','uncertain':'unclear'}[decision],
                originalAcceptable=decision=='valid' if decision!='uncertain' else None,
                deletionPreservesMeaning=decision=='error' if decision!='uncertain' else None,correctedSentence=corrected if decision=='error' else '',reason='语义对照测试用判断。')

def model_row(item,decision='error',corrected=None):
    original_only=item.get('originalOnly',False)
    if 'editOptions' not in item:
        item=dict(item,**s.sentence_evidence(item['originalSentence'],item['candidateStart'],item['candidateEnd'],item['repeatedUnit']))
    corrected=corrected if corrected is not None else item['editOptions'][0]['editedSentence']
    variants=s.comparison_variants(item)
    selected=next((v for v in variants if v['sentence']==corrected),variants[1])
    checks=[]
    for variant in variants:
        accepted=None if decision=='uncertain' else (decision=='valid' or variant['deletedUnits']>=selected['deletedUnits'])
        uses=[dict(role='uncertain' if accepted is None else 'meaningful',phrase=variant['repeatedUnit'],meaning='测试语义依据'+str(i+1)) for i in range(variant['unitCount'])]
        if accepted is False:
            for use in uses[:selected['deletedUnits']-variant['deletedUnits']]:use['role']='redundant'
        checks.append(dict(variantId=variant['variantId'],acceptable=accepted,
                           meaningPreserved=None if decision=='uncertain' else (decision=='error' or variant['variantId']=='original'),
                           unitUses=uses,reason='语义对照测试用判断。'))
    return dict(id=item['id'],variantChecks=checks[:1] if original_only else checks)

def reply(prompt,**kw):
    return json.dumps({'repetitionChecks':[model_row(x) for x in json.loads(prompt.splitlines()[-1])]})

def state(payload,verdicts):
    import review_core as c
    sha=c.review_source_snapshot(payload)['sha256'] if isinstance(payload,dict) else payload
    items=c.repeated_text_candidates(payload)[0] if isinstance(payload,dict) else []
    by_id={x['id']:x for x in items}
    def assessment(i,v,original=False):
        item=by_id.get(i)
        if item:
            result=model_row(dict(item,originalOnly=original),v)
            return (s.normalize_original if original else s.normalize_comparison)(result,item)
        return row(i,v,item['editOptions'][0]['editedSentence'] if item else '')
    return dict(version=s.VERSION,sha256=sha,verdicts=verdicts,complete=all(v!='uncertain' for v in verdicts.values()),
                assessments={i:{'decision':v,'first':assessment(i,v,True),'audit':assessment(i,v) if v=='error' else None} for i,v in verdicts.items()})
