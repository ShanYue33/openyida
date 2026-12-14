import copy,json,os,sys,unittest,threading,time
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch
from types import SimpleNamespace
BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
os.environ.update(YIDA_ENV_PROFILE='formal',YIDA_RUNTIME_CONFIG_PATH=str(BASE/'formal-runtime-config.json'),YIDA_WRITE_ENABLED='false',DINGTALK_NOTIFY_ENABLED='false')
import review_core as c
import document_structure as ds

def payload(body):
    return dict(documentTitle='2026年9月人数确认单',bodyText=c.rich_text_to_plain_text(body),_bodyRichText=body,attachmentTitles=[],mode='trial')

class TableBudgetTests(unittest.TestCase):
    def test_large_table_keeps_all_cells_and_fits_input_budget(self):
        body='<table>'+''.join('<tr>'+''.join('<td>样本%d列%d</td>'%(r,k) for k in range(7))+'</tr>' for r in range(297))+'</table>'
        p=payload(body);before=copy.deepcopy(p);structure=c.source_document_blocks(p)
        view=c.document_review_body(p);plan=c.build_review_execution_plan(p)
        self.assertEqual(sum(len(b.get('cells',[])) for b in structure['blocks']),2079)
        cells=[]
        for line in view.splitlines():cells.extend(json.loads(line.split('] ',1)[1]))
        self.assertEqual(cells,['样本%d列%d'%(r,k) for r in range(297) for k in range(7)])
        chunks=plan['chunks'];self.assertLessEqual(len(chunks),8)
        self.assertEqual(''.join(view[x['coreStart']:x['coreEnd']] for x in chunks),view)
        self.assertTrue(all(len(x['input'])<=plan['safeInputChars'] for x in chunks))
        self.assertEqual(plan['authoredBodyChars'],len(before['bodyText']))
        self.assertEqual(p['_bodyRichText'],before['_bodyRichText'])

    def test_structure_marks_do_not_count_toward_authored_limit(self):
        p=payload('原文。')
        with patch.object(c,'document_review_body',return_value=('结构标记\n'*10001)),patch.object(c,'configured_deap_ai_max_chunks',return_value=100):
            self.assertEqual(c.build_review_execution_plan(p)['authoredBodyChars'],3)

    def test_true_authored_limit_still_rejects(self):
        with self.assertRaises(c.ReviewError) as e:c.build_review_execution_plan(payload('字'*50001))
        self.assertEqual(e.exception.code,'AI_DOCUMENT_TOO_LARGE')

    def test_headers_spans_empty_and_escaped_values_preserved(self):
        p=payload('<table><tr><th rowspan="2">责任部门</th><th colspan="2">工作任务</th></tr><tr><td>任务一</td><td></td></tr><tr><td>生产部</td><td>引号&quot;与换行<br/>继续</td><td>完成</td></tr></table>')
        structure=c.source_document_blocks(p);view=ds.structured_body(structure);context=ds.table_context(structure,view)
        self.assertIn('"rowSpan":2',view);self.assertIn('"colSpan":2',view)
        self.assertIn('责任部门',context);self.assertIn('工作任务',context)
        self.assertIn('[表T1 行2 起列2] ["任务一",""]',view)
        self.assertIn('引号\\"与换行\\n继续',view)
        for chunk in c.build_review_execution_plan(p)['chunks']:self.assertIn('责任部门',chunk['input'])

    def test_long_cell_is_complete_and_every_piece_has_coordinates(self):
        value='长文本内容'*120;p=payload('<table><tr><td>'+value+'</td></tr></table>')
        lines=c.document_review_body(p).splitlines()
        self.assertEqual(''.join(json.loads(line.split('] ',1)[1]) for line in lines),value)
        self.assertTrue(all('[表T1 行1 列1' in line for line in lines))

    def test_incomplete_table_keeps_recoverable_text(self):
        view=c.document_review_body(payload('<table><tr><td>保留原文'))
        self.assertIn('保留原文',view);self.assertIn('结构不完整',view)

    def test_fixed_header_and_summary_never_enter_evidence(self):
        p=payload('<table><tr><td>业务数据</td></tr></table>');p.update(companyName='固定主体污染',summary='摘要污染')
        text=c.build_ai_input_text(p)
        self.assertNotIn('固定主体污染',text);self.assertNotIn('摘要污染',text)

    def test_editor_style_payload_does_not_count_as_authored_text(self):
        raw=json.dumps(['root',{'style':'x'*100000},['table',{},['tr',{},['td',{},'业务内容']]]],ensure_ascii=False)
        p=payload(raw);self.assertEqual(c.build_review_execution_plan(p)['authoredBodyChars'],4)

    def test_summary_many_cell_newlines_fit_without_json_escape_inflation(self):
        p=payload(('业务\n'*2200));r={'documentSummary':''}
        with patch.object(c,'call_dingtalk_ai',return_value='{"documentSummary":"2026年9月人数确认单"}') as call:
            c.ensure_document_summary(p,r)
        self.assertEqual(call.call_count,1);self.assertLess(len(call.call_args.args[0]),9000)
        self.assertEqual(p['_sourceDiagnostics']['summaryRetry']['result'],'current')

    def test_table_budget_health(self):self.assertTrue(c.table_budget_health()['selfTestPassed'])

    def test_parallel_chunks_are_bounded_isolated_and_ordered(self):
        lock=threading.Lock();active=0;peak=0;p={'nested':{'value':'original'}}
        def call(text,request_id,payload):
            nonlocal active,peak
            with lock:active+=1;peak=max(peak,active)
            self.assertEqual(payload['nested']['value'],'original');payload['nested']['value']=text
            time.sleep(.02*(7-int(text)))
            with lock:active-=1
            return text,{'parseSuccess':True}
        with patch.object(c,'call_and_parse_ai_review',side_effect=call),patch.object(c,'log_background'):
            results=c.call_review_chunks([{'index':i,'input':str(i)} for i in range(1,7)],p,'test')
        self.assertEqual([r[0] for r in results],list('123456'));self.assertEqual(peak,3)
        self.assertEqual(p,{'nested':{'value':'original'}})

    def test_parallel_chunk_failure_never_reaches_global_or_persistence(self):
        p=payload('业务正文')
        plan={'reviewMode':'chunked','chunks':[{'index':1,'input':'first'},{'index':2,'input':'last'}]}
        with patch.object(c,'build_review_execution_plan',return_value=plan),patch.object(c,'record_review_plan_diagnostics'),patch.object(c,'build_decision_item_context',return_value=''),patch.object(c,'call_decision_item_assistant_safely'),patch.object(c,'call_review_chunks',return_value=[('ok',{'parseSuccess':True},None),('',{},RuntimeError('late chunk failed'))]),patch.object(c,'build_global_review_input',side_effect=AssertionError('No partial conclusion')),patch.object(c,'create_review_record',side_effect=AssertionError('No partial result write')):
            with self.assertRaisesRegex(RuntimeError,'late chunk failed'):c._run_ai_review_pipeline_base(p)

class FailureSyncTests(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.dict(os.environ,{'YIDA_WRITE_ENABLED':'true'}))
        self.fields={k:k for k in ('status','conclusion','riskSummary','redCount','yellowCount','blueCount','reviewTime','recordId','reviewCount','returnModifyCount')}
        self.data={'status':'审查中','recordId':'','reviewCount':1}
        self.p={'mode':'formal','aiReviewCount':1,'_formalResetReviewCount':1,'_sourceAiWritebackState':{'recordId':''}}
        self.parsed={'details':[],'riskSummary':'原始失败原因','reviewConclusion':'待确认','redCount':0,'yellowCount':0,'blueCount':0}
        for n,v in [('get_form_config',self.fields),('get_source_field_config',{}),('fetch_source_instance',{})]:self.stack.enter_context(patch.object(c,n,return_value=v))
        self.stack.enter_context(patch.object(c,'extract_source_form_data',side_effect=lambda *a:copy.deepcopy(self.data)))
        self.stack.enter_context(patch.object(c,'assert_live_review_source_unchanged'))
        self.stack.enter_context(patch.object(c,'record_source_diagnostics_writeback'))
        self.stack.enter_context(patch.object(c.time,'sleep'))
        self.stack.enter_context(patch.object(c, 'save_source_sync_task'))
        self.write=self.stack.enter_context(patch.object(c,'update_source_record',side_effect=lambda p,d:self.data.update(d)))
    def sync(self):return c.update_formal_failure(self.p,self.parsed,1,0,record_id='failed-record',now_ms=1234567890000)
    def test_status_record_round_and_time_written_together(self):
        self.sync();self.assertEqual(self.data['status'],'审查失败');self.assertEqual(self.data['recordId'],'failed-record');self.assertEqual(self.data['reviewCount'],1);self.assertEqual(self.data['reviewTime'],1234567890000);self.assertEqual(self.write.call_count,1)
    def test_lost_response_is_verified_without_duplicate_write(self):
        def lost(p,d):self.data.update(d);raise TimeoutError('response lost')
        self.write.side_effect=lost;self.sync();self.assertEqual(self.write.call_count,1)
    def test_transient_no_write_is_retried_with_same_identity(self):
        calls=[]
        def write(p,d):
            calls.append(copy.deepcopy(d))
            if len(calls)==1:raise TimeoutError('not sent')
            self.data.update(d)
        self.write.side_effect=write;self.sync();self.assertEqual(len(calls),2);self.assertEqual(calls[0],calls[1])
    def test_persisted_retry_does_not_write_again(self):
        self.sync();self.sync();self.assertEqual(self.write.call_count,1)
    def test_new_round_or_terminal_success_blocks_stale_failure(self):
        for change in ({'reviewCount':2},{'status':'审查完成'},{'recordId':'new-record'}):
            self.data={'status':'审查中','recordId':'','reviewCount':1,**change}
            with self.assertRaises(c.ReviewError) as e:self.sync()
            self.assertEqual(e.exception.code,'FAILURE_RESULT_CHANGED')
        self.write.assert_not_called()
    def test_authored_change_blocks_write(self):
        with patch.object(c,'assert_live_review_source_unchanged',side_effect=c.ReviewError('REVIEW_SOURCE_CHANGED','changed')):
            with self.assertRaises(c.ReviewError):self.sync()
        self.write.assert_not_called()
    def test_missing_central_record_never_writes_dangling_source(self):
        with self.assertRaises(c.ReviewError):c.update_formal_failure(self.p,self.parsed,1,0)
        self.write.assert_not_called()
    def test_unpersisted_failure_is_reported_after_bounded_retry(self):
        self.write.side_effect=TimeoutError('not sent')
        with self.assertRaises(c.ReviewError) as e:self.sync()
        self.assertEqual(e.exception.code,'FAILURE_SYNC_PENDING');self.assertEqual(self.write.call_count,3)
    def test_handler_keeps_processing_round_and_shared_failure_time(self):
        ctx=SimpleNamespace(log=lambda *a:None,error=lambda *a:None)
        for name in ('record_source_diagnostics_failure','notify_formal_review_result','safe_write_flow_diagnostics'):
            self.stack.enter_context(patch.object(c,name,return_value=''))
        create=self.stack.enter_context(patch.object(c,'create_review_record',return_value='failed-record'))
        flow=self.stack.enter_context(patch.object(c,'safe_complete_flow_task',return_value=''))
        with patch.object(c,'current_time_ms',return_value=1234567890000):result=c.handle_failure(ctx,self.p,'failure-test',c.ReviewError('AI_DOCUMENT_TOO_LARGE','too large'))
        self.assertEqual(create.call_args.args[4],1);self.assertEqual(self.data['reviewCount'],1)
        self.assertEqual(create.call_args.args[2],self.data['reviewTime']);self.assertEqual(flow.call_count,1)
    def test_handler_does_not_advance_flow_on_source_sync_failure(self):
        ctx=SimpleNamespace(log=lambda *a:None,error=lambda *a:None)
        for name in ('record_source_diagnostics_failure','notify_formal_review_result','safe_write_flow_diagnostics'):
            self.stack.enter_context(patch.object(c,name,return_value=''))
        self.stack.enter_context(patch.object(c,'create_review_record',return_value='failed-record'))
        flow=self.stack.enter_context(patch.object(c,'safe_complete_flow_task'))
        self.write.side_effect=TimeoutError('not sent')
        result=c.handle_failure(ctx,self.p,'failure-test',c.ReviewError('AI_DOCUMENT_TOO_LARGE','too large'))
        flow.assert_not_called();self.assertEqual(result['flowActionStatus'],'not_attempted')

class ProcessWritebackTests(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(c,'dingtalk_yida_write_openapi_context',return_value=('app','user','token','access')))
        self.stack.enter_context(patch.object(c,'resolve_source_form_instance_id_for_writeback',return_value='process'))
        self.stack.enter_context(patch.object(c,'get_form_config',return_value={'detailTable':'details','historyDetailTable':'history'}))
        self.stack.enter_context(patch.object(c,'fetch_dingtalk_yida_process_instance',return_value={'processInstanceId':'process','formInstId':'process'}))
        self.stack.enter_context(patch.object(c.source_recovery,'verify',side_effect=lambda _,p,**kw:{'process':c.fetch_dingtalk_yida_process_instance(p,p['processInstanceId'])}))
        self.validate=self.stack.enter_context(patch.object(c,'validate_process_context_for_source_writeback'))
        self.stack.enter_context(patch.object(c,'assert_live_review_source_unchanged'))
        self.api=self.stack.enter_context(patch.object(c,'dingtalk_yida_openapi_request',return_value={'success':True}))
        self.p={'mode':'formal','sourceFormUuid':'form','sourceFormInstId':'process','processInstanceId':'process'}
    def test_process_result_uses_data_endpoint_with_all_subtables(self):
        data={'status':'审查完成','details':[{'original':'结结束'}],'history':[]}
        c.dingtalk_yida_update_form_instance_data(self.p,data,'updateSourceRecord')
        self.assertEqual(self.api.call_count,3);args=self.api.call_args_list[0].args
        self.assertEqual(args[1],'PUT');self.assertTrue(args[2].endswith('/v1.0/yida/processes/instances'))
        self.assertEqual(args[3]['processInstanceId'],'process');self.assertNotIn('formInstanceId',args[3]);self.assertNotIn('taskId',args[3])
        self.assertEqual(json.loads(args[3]['updateFormDataJson']),{'status':'审查完成'});self.validate.assert_called_once()
        for call in self.api.call_args_list[1:]:
            self.assertEqual(call.args[2],c.DINGTALK_YIDA_FORM_INSTANCE_COMPONENTS_UPDATE_URL)
            self.assertTrue(call.args[3]['useLatestFormSchemaVersion'])
            self.assertTrue(call.args[3]['noExecuteExpression'])
            self.assertEqual(call.args[3]['formInstanceIdList'],['process'])
    def test_process_identity_mismatch_blocks_mutation(self):
        for data in ({'processInstanceId':'other'},{'processInstanceId':'process','formInstId':'other'},{}):
            with patch.object(c,'fetch_dingtalk_yida_process_instance',return_value=data):
                with self.assertRaises(c.ReviewError):c.dingtalk_yida_update_form_instance_data(self.p,{'status':'审查失败'},'updateSourceRecord')
        self.api.assert_not_called()
    def test_ordinary_form_retains_form_endpoint(self):
        p={**self.p,'mode':'trial'};p.pop('processInstanceId')
        c.dingtalk_yida_update_form_instance_data(p,{'status':'审查完成'},'updateSourceRecord')
        self.assertEqual(self.api.call_args.args[2],c.DINGTALK_YIDA_FORM_INSTANCE_UPDATE_URL)
        self.assertIn('formInstanceId',self.api.call_args.args[3]);self.validate.assert_not_called()

if __name__=='__main__':unittest.main()
