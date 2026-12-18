import argparse,copy,hashlib,json,os,pathlib,time
import review_core as c
import repetition_semantics as s
assert os.environ.get('YIDA_WRITE_ENABLED')=='false'
assert os.environ.get('DINGTALK_NOTIFY_ENABLED')=='false'
parser=argparse.ArgumentParser();parser.add_argument('--output',required=True,type=pathlib.Path);args=parser.parse_args()
body='<p>发展规划经经理层集体讨论确定。</p><p>2026年SMT中标一供供方按计划交付物料。</p><p>这件事情已经结结束。</p><p>本次工作请按按照计划推进。</p><p>采购和和生产部门共同配合。</p><p>工程技术部部长负责协调资源。</p><p>总装装配工序按计划推进。</p>'
p=dict(mode='trial',documentTitle='关于生产现场工作安排的通知',documentType='通知',bodyText=c.rich_text_to_plain_text(body),_bodyRichText=body,attachmentTitles=[])
original=copy.deepcopy(p);exchanges=[];real=c.call_dingtalk_ai
def trace(prompt,*a,**kw):
    answer=real(prompt,*a,**kw);exchanges.append(dict(requestId=kw.get('request_id'),prompt=prompt,response=answer));return answer
c.call_dingtalk_ai=trace
start=time.monotonic();parsed=c.run_ai_review_pipeline(p,request_id='v181-synthetic-full-pipeline-'+str(time.time_ns()));elapsed=time.monotonic()-start
items,complete=c.repeated_text_candidates(p);verdicts=s.verified_verdicts(p['_repeatedTextState'],c.review_source_snapshot(p)['sha256'])
checks={x['token']:verdicts.get(x['id']) for x in items};expected={'按按':'error','和和':'error','部部':'valid','装装':'valid','经经':'valid','供供':'valid','结结':'error'}
report=dict(kind='synthetic_read_only_full_ai_pipeline',codeHashes={n:hashlib.sha256((pathlib.Path(c.__file__).parent/n).read_bytes()).hexdigest() for n in ('review_core.py','repeated_text.py','repetition_semantics.py','formal-runtime-config.json')},elapsedSeconds=elapsed,checks=checks,parsed=parsed,semanticState=p['_repeatedTextState'],exchanges=exchanges,businessWrites=False,workflowOperations=False)
try:
    assert complete and checks==expected,checks
    assert parsed['parseSuccess'] and parsed['redCount']==0,parsed
    repeats=[x for x in parsed['details'] if c.repeated_text.is_detail(x)]
    assert len(repeats)==3,repeats
    assert all(x['riskLevel']=='黄色预警' for x in repeats),repeats
    assert c.decide_route(parsed['redCount'],parsed['reviewConclusion'])=='pass_to_review'
    assert all(p[k]==v for k,v in original.items())
    assert elapsed<180,('full pipeline exceeds current function timeout',elapsed)
    report.update(passed=True,sourcePreserved=True,yellowNoAutoReturn=True)
except AssertionError as e:
    report.update(passed=False,failure=str(e))
args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(dict(regressionProgress=True,pipeline=True,passed=report['passed'],checks=checks,elapsedSeconds=elapsed),ensure_ascii=False),flush=True)
raise SystemExit(0 if report['passed'] else 1)
