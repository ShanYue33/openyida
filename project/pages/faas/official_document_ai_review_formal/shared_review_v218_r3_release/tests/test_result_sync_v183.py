import copy, json, os, sys, unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import ExitStack
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import review_core as c
from test_table_budget_failure import FailureSyncTests

class InitialFailureTests(FailureSyncTests):
    def test_initial_zero_is_writable_only_with_matching_snapshot(self):
        self.data={'status':None,'recordId':'','reviewCount':0}
        self.p['_formalStartState']=c.source_state_projection(self.p,self.data)
        self.sync()
        self.assertEqual(self.data['status'],'审查失败'); self.assertEqual(self.data['reviewCount'],1)
    def test_initial_zero_without_snapshot_is_rejected(self):
        self.data={'status':None,'recordId':'','reviewCount':0}
        with self.assertRaises(c.ReviewError):self.sync()
        self.write.assert_not_called()
    def test_snapshot_new_completed_result_blocks_old_failure(self):
        self.p['_formalStartState']=c.source_state_projection(self.p,self.data)
        self.data.update(status='审查完成',recordId='new')
        with self.assertRaises(c.ReviewError):self.sync()
        self.write.assert_not_called()

class SyncTests(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        self.fields={k:k for k in ('status','reviewCount','reviewTime','recordId','conclusion','riskSummary','redCount','yellowCount','blueCount','returnModifyCount','detailTable')}
        self.data={'status':'','reviewCount':0,'recordId':''}
        self.p={'mode':'formal','documentTitle':'测试','bodyText':'这件事情已经结结束。','attachmentTitles':[], 'requestId':'same-trigger'}
        self.p['_reviewSourceHash']=c.review_source_snapshot(self.p)['sha256']
        self.stack.enter_context(patch.object(c,'get_form_config',return_value=self.fields))
        self.stack.enter_context(patch.object(c,'get_source_field_config',return_value={}))
        self.stack.enter_context(patch.object(c,'fetch_source_instance',return_value={}))
        self.stack.enter_context(patch.object(c,'extract_source_form_data',side_effect=lambda *a:copy.deepcopy(self.data)))
        self.stack.enter_context(patch.object(c,'apply_source_form_data'))
        self.stack.enter_context(patch.object(c.time,'sleep'))
        self.receipt=self.stack.enter_context(patch.object(c,'save_source_sync_task'))
        self.write=self.stack.enter_context(patch.object(c,'update_source_record',side_effect=lambda p,d,**k:self.data.update(d)))
        for n in ('complete_flow_task','safe_complete_flow_task','run_ai_review_pipeline','notify_formal_review_result'):
            self.stack.enter_context(patch.object(c,n,side_effect=AssertionError('sync must not call '+n)))
        self.p['_formalStartState']=c.source_state_projection(self.p,self.data)
        self.p['_flowCompensationTask']={'routeDecision':'pass_to_review'}
        c.attach_source_sync(self.p, {'status':'审查完成','recordId':'','reviewCount':1,'reviewTime':123,'detailTable':[{'snippet':'结结束'}]},1)
        self.task=self.p['_flowCompensationTask']
    def sync(self):return c.synchronize_source_result(self.p,'record1',self.task)
    def test_result_only_sync_and_idempotent_readback(self):
        self.sync();self.sync();self.assertEqual(self.write.call_count,1)
        self.assertEqual(self.data['recordId'],'record1');self.assertEqual(self.task['sourceSync']['status'],'synced')
    def test_uncertain_response_reads_persistence_before_retry(self):
        def lost(p,d,**kw):self.data.update(d);raise TimeoutError('lost response')
        self.write.side_effect=lost;self.sync();self.assertEqual(self.write.call_count,1)
    def test_new_result_or_new_round_never_overwritten(self):
        for d in ({'recordId':'new'},{'reviewCount':2},{'status':'审查完成'}):
            self.data={'status':'','reviewCount':0,'recordId':'',**d}
            with self.assertRaises(c.ReviewError):self.sync()
        self.write.assert_not_called()
    def test_authored_hash_drift_never_writes(self):
        self.p['bodyText']='正文已更改'
        with self.assertRaises(c.ReviewError):self.sync()
        self.write.assert_not_called()
    def test_permission_error_no_blind_retry(self):
        self.write.side_effect=c.ReviewError('DENIED','没有权限')
        with self.assertRaises(c.ReviewError):self.sync()
        self.assertEqual(self.write.call_count,1)
    def test_readback_of_detail_rows_ignores_platform_row_identity_only(self):
        self.assertTrue(c.source_sync_patch_matches(self.p,{'detailTable':[{'snippet':'结结束','id':'server'}]}, {'detailTable':[{'snippet':'结结束'}]}))
        self.assertFalse(c.source_sync_patch_matches(self.p,{'detailTable':[{'snippet':'结束','id':'server'}]}, {'detailTable':[{'snippet':'结结束'}]}))
    def test_empty_subtable_editor_placeholder_is_empty_not_sync_failure(self):
        self.assertTrue(c.source_sync_patch_matches(self.p,{'detailTable':[{'id':'placeholder','snippet':'','title':None}]},{'detailTable':[]}))
        self.assertFalse(c.source_sync_patch_matches(self.p,{'detailTable':[{'id':'placeholder','snippet':'保留的历史问题'}]},{'detailTable':[]}))
        self.assertFalse(c.source_sync_patch_matches(self.p,{'detailTable':[{'amount':0}]},{'detailTable':[]}))
    def test_pending_error_preserves_success_record_and_diagnostics(self):
        self.p['_formalReviewRecordId']='record1';self.p['_formalPersistedResult']={'reviewConclusion':'审查通过'}
        with patch.object(c,'create_review_record',side_effect=AssertionError('duplicate record')):
            r=c.handle_failure(None,self.p,'same-trigger',c.ReviewError('DENIED','没有权限'))
        self.assertEqual(r['recordId'],'record1');self.assertEqual(r['flowActionStatus'],'not_attempted')
        self.assertIn('没有权限',self.task['sourceSync']['diagnostics']['originalError'])

class IdentityTests(unittest.TestCase):
    def test_openapi_batch_read_record_identity_is_preserved(self):
        self.assertEqual(c.extract_record_id({'formInstanceId':'saved','formData':{}}),'saved')
        self.assertEqual(c.extract_record_id({'result':[{'formInstanceId':'saved'}]}),'saved')
    def test_redelivery_after_human_handoff_does_not_reenter_actor_gate(self):
        with ExitStack() as s:
            for name in ('require_formal_runtime_ready', 'hydrate_formal_payload',
                         'prepare_north_america_image_only_payload', 'validate_payload',
                         'log_background', 'leave_request_once'):
                s.enter_context(patch.object(c, name))
            s.enter_context(patch.object(c, 'enter_request_once', return_value=True))
            s.enter_context(patch.object(c, 'is_formal_no_text_body_outcome', return_value=False))
            s.enter_context(patch.object(c, 'build_idempotent_result_if_done', return_value={'recordId':'saved'}))
            gate=s.enter_context(patch.object(c, 'wait_for_formal_source_actor'))
            fail=s.enter_context(patch.object(c, 'handle_failure'))
            c.formal_process_background_review_job({'mode':'formal','requestId':'same-trigger'})
        gate.assert_not_called();fail.assert_not_called()
    def test_failure_after_already_synced_submission_does_not_requeue(self):
        rf=c.REVIEW_RECORD_FIELDS
        row={'formInstId':'saved','formData':{rf['reviewStatus']:'审查完成'}}
        with patch.object(c,'find_same_submission_record',return_value=row), \
             patch.object(c,'parse_flow_compensation_task',return_value={'sourceSync':{'status':'synced'}}), \
             patch.object(c,'source_sync_pending_result') as pending:
            r=c.handle_failure(None,{'mode':'formal'},'same',RuntimeError('late error'))
        pending.assert_not_called();self.assertTrue(r['idempotent'])
    def test_ambiguous_create_error_reuses_saved_success(self):
        rf=c.REVIEW_RECORD_FIELDS
        data={rf['reviewStatus']:'审查完成',rf['reviewConclusion']:'审查通过',rf['redCount']:0}
        p={'mode':'formal','requestId':'submission'}
        with patch.object(c,'find_same_submission_record',return_value={'formInstId':'persisted','formData':data}), \
             patch.object(c,'parse_flow_compensation_task',return_value={'sourceSync':{'status':'pending'}}), \
             patch.object(c,'source_sync_pending_result',return_value={'recordId':'persisted'}) as pending, \
             patch.object(c,'create_review_record',side_effect=AssertionError('duplicate central record')):
            result=c.handle_failure(None,p,'submission',TimeoutError('create response lost'))
        self.assertEqual(result['recordId'],'persisted');self.assertEqual(pending.call_args.args[1],'persisted')
    def test_same_submit_is_checked_before_force_review(self):
        rf=c.REVIEW_RECORD_FIELDS;row={'formInstId':'saved','formData':{rf['reviewStatus']:'审查完成',rf['flowActionPayload']:json.dumps({'sourceSync':{'status':'pending'}})}}
        with patch.object(c,'find_same_submission_record',return_value=row),patch.object(c,'formal_force_review_reason',side_effect=AssertionError('must not bypass exact lookup')):
            result=c.build_idempotent_result_if_done({'mode':'formal','requestId':'formal-1-1234567890'})
        self.assertTrue(result['idempotent']);self.assertEqual(result['status'],'source_sync_pending')
    def test_sync_receipt_uses_central_owner_not_source_writer(self):
        p={'mode':'formal','_flowCompensationTask':{'recordWriteUserId':'creator'}}
        with patch.object(c,'update_flow_compensation_record') as write:c.save_source_sync_task(p,'record')
        self.assertEqual(write.call_args.args[0]['recordWriteUserId'],'creator')
    def test_start_waits_for_ai_todo_then_checks_permission_once(self):
        p={'mode':'formal','processInstanceId':'p'}
        with patch.dict(os.environ,{'YIDA_WRITE_ENABLED':'true','YIDA_WRITE_USER_ID':'service'}), \
             patch.object(c,'resolve_current_todo_context',side_effect=[{}, {}, {'taskId':'ai'}]) as resolve, \
             patch.object(c,'todo_context_is_digital_employee_ai_review',return_value=True), \
             patch.object(c,'fetch_dingtalk_yida_process_instance',return_value={}) as read, \
             patch.object(c,'validate_process_context_for_source_writeback'), \
             patch.object(c,'apply_current_todo_context'),patch.object(c.time,'sleep'):
            c.wait_for_formal_source_actor(p)
        self.assertEqual(resolve.call_count,3);read.assert_called_once()
        self.assertEqual(read.call_args.args[0]['userId'],'service')
    def test_human_todo_is_not_a_ready_ai_task(self):
        with patch.dict(os.environ,{'YIDA_WRITE_ENABLED':'true'}), \
             patch.object(c,'resolve_current_todo_context',return_value={'taskId':'human'}), \
             patch.object(c,'todo_context_is_digital_employee_ai_review',return_value=False), \
             patch.object(c,'fetch_dingtalk_yida_process_instance') as read:
            with self.assertRaises(c.ReviewError):c.wait_for_formal_source_actor({'processInstanceId':'p'})
        read.assert_not_called()
    def test_non_json_failure_has_no_fake_json_error_suffix(self):
        self.assertNotIn('jsonError',c.build_failure_summary('没有权限','request',{}))
    def test_source_reader_and_writer_use_service_not_initiator(self):
        with patch.dict(os.environ,{'YIDA_WRITE_USER_ID':'service','YIDA_SYSTEM_TOKEN':'secret'}),patch.object(c,'get_dingtalk_access_token',return_value='access'):
            p={'mode':'formal','userId':'initiator','writeUserId':'different','triggerUserId':'initiator'}
            self.assertEqual(c.source_service_user_id(p),'service')
            self.assertEqual(c.dingtalk_yida_write_openapi_context(p)[1],'service')
            central=c.review_record_write_payload({**p,'initiatorUserId':'initiator'})
            self.assertEqual(c.dingtalk_yida_write_openapi_context(central)[1],'service')
    def test_permission_body_http500_is_not_transient(self):
        self.assertFalse(c.should_retry_source_instance_response(500,'没有权限'))
        self.assertFalse(c.should_retry_source_instance_data({'code':'innerError','message':'没有权限'}))
        self.assertTrue(c.should_retry_source_instance_response(503,'server unavailable'))

if __name__=='__main__':unittest.main()
