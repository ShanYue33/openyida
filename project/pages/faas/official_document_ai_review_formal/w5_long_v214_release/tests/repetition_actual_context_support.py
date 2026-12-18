"""Frozen authored business contexts; labels stay outside model prompts."""
import copy
import json
from pathlib import Path
import review_core as c
from repetition_multisite_support import validate

CORPUS = Path(__file__).with_name('repetition_actual_context_cases.json')


def cases():
    return json.loads(CORPUS.read_text(encoding='utf-8'))['cases']


def payload(case):
    return dict(mode='trial', documentType='请示', **copy.deepcopy(case['payload']))


def candidates(p, case):
    items, complete = c.repeated_text_candidates(p)
    assert complete and len(items) == len(case['expectedOccurrences'])
    assert len({x['id'] for x in items}) == len(items)
    for item, expected in zip(items, case['expectedOccurrences']):
        assert item['token'] == expected['token']
        assert item['location'] == expected['location']
        assert item['originalSentence'] == expected['sentence']
    return items
