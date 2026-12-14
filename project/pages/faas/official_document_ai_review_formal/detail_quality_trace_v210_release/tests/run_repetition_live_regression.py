"""Opt-in actual AI regression. Never calls review/write/workflow entry points.

Provide current AI credentials via environment, and explicitly disable Yida
writes and notifications. Expected labels are used only after model inference.
The prompt, candidate generator, judge and final filter are production code.
"""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--case', action='append', dest='case_ids', help='Explicit focused cases; omit for the complete corpus')
    parser.add_argument('--workers', type=int, choices=(1,2,3), default=1)
    args = parser.parse_args()
    for flag in ('YIDA_WRITE_ENABLED', 'DINGTALK_NOTIFY_ENABLED'):
        if os.environ.get(flag, '').lower() != 'false':
            parser.error(flag + ' must be explicitly false')
    if sys.flags.optimize:
        parser.error('Do not use -O: regression assertions must be enabled')
    import review_core as c
    import repetition_semantics as s
    import repetition_regression_support as corpus
    import repetition_multisite_support as multisite
    import repetition_actual_context_support as actual_context

    sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    report = dict(startedAt=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  kind='actual_ai_read_only_specialist_regression',
                  businessWrites=False, workflowOperations=False,
                  prompt='production original-only assessment then independent deletion audit; no extra hints or expected labels',
                  codeHashes={n: sha(BASE / n) for n in ('review_core.py', 'repeated_text.py', 'repetition_semantics.py', 'formal-runtime-config.json')},
                  corpusSha256=sha(corpus.CORPUS), multisiteCorpusSha256=sha(multisite.CORPUS), results=[])
    args.output.parent.mkdir(parents=True, exist_ok=True)

    def save():
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    report['actualContextCorpusSha256'] = sha(actual_context.CORPUS)
    selected = corpus.cases()+multisite.cases()+actual_context.cases()
    if args.case_ids:
        if not set(args.case_ids) <= {x['id'] for x in selected}:
            parser.error('Unknown case ID')
        selected = [x for x in selected if x['id'] in args.case_ids]
    report['scope'] = 'focused' if args.case_ids else 'complete_corpus'
    def evaluate(case):
        started=time.monotonic()
        suite = actual_context if 'payload' in case else multisite if 'expectedOccurrences' in case else corpus
        p = suite.payload(case)
        items = suite.candidates(p, case)
        exchanges = []

        def call(prompt, suffix):
            # Exactly the production specialist prompt, without expected answers,
            # corpus origin, business IDs or manual semantic explanations.
            answer = c.call_dingtalk_ai(prompt, request_id='repetition-regression-' + str(time.time_ns()) + '-' + suffix, payload=p)
            exchanges.append(dict(suffix=suffix, prompt=prompt, response=answer))
            return answer

        state = s.judge(items, call, c.configured_deap_ai_max_input_chars())
        result = dict(id=case['id'], documentNo=case.get('documentNo'), origin=case['origin'],
                      expected=case.get('expected',case.get('expectedOccurrences')), state=state, exchanges=exchanges)
        try:
            result.update(suite.validate(case, p, items, state), passed=True)
        except Exception as exc:
            result.update(passed=False, failure=type(exc).__name__+': '+str(exc))
        result['elapsedSeconds']=time.monotonic()-started
        return result
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        pending=[pool.submit(evaluate,case) for case in selected]
        for future in as_completed(pending):
            result=future.result();report['results'].append(result);save()
            print(json.dumps(dict(regressionProgress=True,id=result['id'],passed=result['passed'],
                actual=result['state'].get('verdicts',{}),calls=result['state']['calls']),ensure_ascii=False),flush=True)
    report.update(finishedAt=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  passed=sum(x['passed'] for x in report['results']), total=len(report['results']))
    report['allPassed'] = report['passed'] == report['total']
    save()
    return 0 if report['allPassed'] else 1


if __name__ == '__main__':
    sys.exit(main())
