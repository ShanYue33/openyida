"""Test-only corpus and assertions; expected labels never enter live AI prompts."""
import copy
import html
import json
from pathlib import Path

import review_core as c
import repeated_text as r
import repetition_semantics as s

CORPUS = Path(__file__).with_name('repetition_regression_cases.json')


def cases():
    return json.loads(CORPUS.read_text(encoding='utf-8'))['cases']


def payload(case):
    text = html.escape(case['text'])
    body = '<p>相关事项说明。</p>'
    title = case.get('title', '事项说明')
    attachments = []
    if case['kind'] == 'title':
        title = case['text']
    elif case['kind'] == 'attachment':
        attachments = [case['text']]
    elif case['kind'] == 'table':
        body = '<table>' + ('<tr><td>'+html.escape(case.get('header','工序'))+'</td></tr>') * (case['row'] - 1)
        body += '<tr><td>' + text + '</td></tr></table>'
    else:
        body = '<p>背景说明。</p>' * (case.get('line', 1) - 1) + '<p>' + text + '</p>'
    return dict(mode='trial', documentType='通报', documentTitle=title,
                bodyText=c.rich_text_to_plain_text(body), _bodyRichText=body,
                attachmentTitles=attachments)


def candidates(p, case):
    items, complete = c.repeated_text_candidates(p)
    assert complete and len(items) == 1, (case['id'], 'unexpected candidate coverage', items)
    item = items[0]
    assert item['token'] == case['token'], (case['id'], item['token'])
    assert item['originalSentence'] == case['text'], (case['id'], item['originalSentence'])
    assert item['kind'] == ('body' if case['kind'] == 'table' else case['kind'])
    if case.get('location'):
        assert item['location'] == case['location'], (case['id'], item['location'])
    return items


def bind(p, state):
    state = copy.deepcopy(state)
    state['sha256'] = c.review_source_snapshot(p)['sha256']
    p['_repeatedTextState'] = state
    return state


def validate(case, p, items, state):
    """Assert the real semantic state and downstream display/history contract."""
    state = bind(p, state)
    authored_keys = ('documentTitle', 'bodyText', '_bodyRichText', 'attachmentTitles')
    original = {k: copy.deepcopy(p.get(k)) for k in authored_keys}
    source_hash = c.review_source_snapshot(p)['sha256']
    expected = {x['id']: case['expected'] for x in items}
    assert state['complete'], (case['id'], 'incomplete semantic check', state)
    assert s.verified_verdicts(state, state['sha256']) == expected, (case['id'], state)
    for item in items:
        if case['expected'] == 'error':
            assessment = state['assessments'][item['id']]
            first=assessment['first']
            if first.get('originalOnly'):
                assert first['originalAcceptable'] is False
            else:
                assert first['decision']=='error' and first['correctedSentence']==assessment['audit']['correctedSentence']
            for phase in ('audit',):
                assert assessment[phase]['correctedSentence'] == case['correctedSentence'], (case['id'], phase, assessment)
    # Deliberately inject both generic model claims: semantic evidence must win.
    for rule in ('K4 标点与文字表述规范', 'W5 错别字、漏字、多字'):
        claims = [dict(issueTitle='重复字错误', riskLevel='红色风险', rule=rule,
                       location=x['location'], sourceRef=x['sourceRef'], originalSnippet=x['context'],
                       description='重复输入了文字', suggestion='删除重复字', handleType='修改后再提交') for x in items]
        out = dict(parseSuccess=True, details=claims)
        c.apply_final_source_boundary(p, out)
        assert out['redCount'] == 0, (case['id'], out)
        assert out['yellowCount'] == (1 if case['expected'] == 'error' else 0), (case['id'], out)
        assert c.decide_route(out['redCount'], out['reviewConclusion']) == 'pass_to_review'
        assert len(out['details']) == (1 if case['expected'] == 'error' else 0), (case['id'], out)
        if out['details']:
            assert out['details'][0]['location'] == items[0]['location']
            assert out['details'][0]['originalSnippet'] == items[0]['context']
        rows = c.build_record_detail_rows(out['details'], c.REVIEW_RECORD_FIELDS)
        assert len(c.deduplicate_review_detail_rows(rows, c.REVIEW_RECORD_FIELDS)) == len(rows)
        source_rows = c.build_source_detail_rows_from_review_record_rows(rows, next(iter(c.FORM_FIELD_MAPS.values())))
        assert len(source_rows) == len(rows)
    # Old erroneous rows are resolved only for explicit valid decisions.
    old = c.build_record_detail_rows(r.findings(items, {x['id']: 'error' for x in items}), c.REVIEW_RECORD_FIELDS)
    expected_resolved = {0} if case['expected'] == 'valid' else set()
    assert c.normal_repeated_text_history(old, c.REVIEW_RECORD_FIELDS, p) == expected_resolved
    assert c.unmatched_repeated_text_history(old, rows, c.REVIEW_RECORD_FIELDS, p) == expected_resolved
    # Diagnostics may be added by the filter; the authored source must not change.
    assert {k: p.get(k) for k in authored_keys} == original, (case['id'], 'authored payload was modified')
    assert c.review_source_snapshot(p)['sha256'] == source_hash
    return dict(id=case['id'], decision=case['expected'], sourcePreserved=True,
                redCount=out['redCount'], yellowCount=out['yellowCount'],
                historyResolved=bool(expected_resolved), location=items[0]['location'])
