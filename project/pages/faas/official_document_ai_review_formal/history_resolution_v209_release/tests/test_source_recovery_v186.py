import copy,json,sys,unittest
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import review_core as c
import source_recovery as r
import test_result_sync_v183 as sync_tests


class SourceIdentityTests(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        self.p={'mode':'formal','appType':c.APP_TYPE_DEFAULT,'sourceFormUuid':'FORM-TEST','sourceFormInstId':'P','processInstanceId':'P'}
        self.data={'title':'测试标题','body':'结结束','files':[]}
        self.process={'processInstanceId':'P','formUuid':'FORM-TEST','data':self.data}
        self.form={'formInstId':'P','formUuid':'FORM-TEST','data':self.data}
        self.stack.enter_context(patch.dict(c.FORM_SOURCE_FIELDS,{'FORM-TEST':{'documentTitle':'title','bodyRichText':'body','attachments':'files'}}))
        self.proc=self.stack.enter_context(patch.object(c,'fetch_dingtalk_yida_process_instance',side_effect=lambda *a:copy.deepcopy(self.process)))
        self.frm=self.stack.enter_context(patch.object(c,'fetch_dingtalk_yida_form_instance_by_id',side_effect=lambda *a:copy.deepcopy(self.form)))
    def test_same_id_only_after_two_authenticated_api_results(self):
        self.p.update(triggerSource='yida_process_connector',_verifiedResultRefreshSameInstance=True)
        self.assertFalse(c.source_form_id_equal_process_id_is_allowed(self.p,'sourceFormInstId','P'))
        r.verify(c,self.p)
        self.assertTrue(c.source_form_id_equal_process_id_is_allowed(self.p,'sourceFormInstId','P'))
        self.proc.assert_called_once();self.frm.assert_called_once()
    def test_different_ids_need_actual_server_link(self):
        self.p['sourceFormInstId']='F';self.form['formInstId']='F'
        with self.assertRaises(c.ReviewError):r.verify(c,self.p)
        self.process['formInstId']='F';r.verify(c,self.p)
        self.assertTrue(r.verified(c,self.p))
    def test_different_ids_can_be_proved_by_form_back_reference(self):
        self.p['sourceFormInstId']='F';self.form.update(formInstId='F',processInstanceId='P')
        r.verify(c,self.p);self.assertTrue(r.verified(c,self.p))
    def test_wrong_relation_rejects_even_with_same_original_text(self):
        self.process['formInstId']='OTHER'
        with self.assertRaises(c.ReviewError):r.verify(c,self.p)
        self.frm.assert_not_called()
    def test_wrong_form_or_missing_process_identity_rejected(self):
        for update in ({'formUuid':'OTHER'},{'processInstanceId':''}):
            self.process.update(update)
            with self.assertRaises(c.ReviewError):r.verify(c,self.p)
    def test_durable_task_recovery_reproves_without_private_context(self):
        r.verify(c,self.p)
        persisted=json.loads(json.dumps({k:self.p[k] for k in ('mode','appType','sourceFormUuid','sourceFormInstId','processInstanceId')}))
        r.verify(c,persisted);self.assertEqual(self.proc.call_count,2)
    def test_source_change_between_identity_reads_is_rejected(self):
        self.form['data']=dict(self.data,body='正文已经修改')
        with self.assertRaises(c.ReviewError) as err:r.verify(c,self.p)
        self.assertEqual(err.exception.code,'SOURCE_IDENTITY_SNAPSHOT_CHANGED')
    def test_forged_or_other_process_proof_is_not_authority(self):
        self.p['_serverSourceIdentity']={'binding':r.binding(c,self.p),'seal':'forged'}
        self.assertFalse(r.verified(c,self.p));r.verify(c,self.p)
        self.p['processInstanceId']='OTHER';self.assertFalse(r.verified(c,self.p))
    def test_identity_failure_is_deterministic(self):
        for code in ('SOURCE_IDENTITY_MISMATCH','SOURCE_FORM_INST_ID_INVALID','SOURCE_SYNC_SCHEMA_MISMATCH','SOURCE_SYNC_CONFLICT'):
            self.assertEqual(r.error_policy(c,c.ReviewError(code,'invalid')),'blocked')
        self.assertEqual(r.error_policy(c,TimeoutError('timeout')),'retry')


class ResultRecoveryTests(sync_tests.SyncTests):
    def setUp(self):
        super().setUp()
        self.fields['historyDetailTable']='history'
        self.p['_formalStartState']=c.source_state_projection(self.p,self.data)
        self.task['sourceSync']['data']=c.source_sync_pack({'patch':{
            'status':'审查完成','recordId':'record1','reviewCount':1,'reviewTime':123,
            'detailTable':[{'snippet':'结结束'}],'history':[{'snippet':'原历史','round':0}]},
            'before':self.p['_formalStartState']})
    def test_current_success_history_failure_retries_only_history(self):
        calls=[]
        def write(p,d,**kw):
            calls.append(copy.deepcopy(d))
            self.data.update({k:v for k,v in d.items() if k!='history'})
            if len(calls)==1:raise TimeoutError('history not delivered')
            self.data.update(d)
        self.write.side_effect=write;self.sync()
        self.assertEqual(set(calls[1]),{'history'})
        self.assertEqual(len(self.data['history']),1)
        self.sync();self.assertEqual(len(calls),2)
    def test_response_lost_after_both_tables_committed_does_not_append(self):
        def write(p,d,**kw):self.data.update(d);raise TimeoutError('response lost')
        self.write.side_effect=write;self.sync()
        self.assertEqual(self.write.call_count,1);self.assertEqual(len(self.data['history']),1)
    def test_zero_count_missing_is_not_success(self):
        self.assertFalse(c.source_sync_patch_matches(self.p,{}, {'redCount':0}))
        self.assertTrue(c.source_sync_patch_matches(self.p,{'redCount':0},{'redCount':0}))
    def test_first_error_survives_latest_identity_error_and_identifies_fields(self):
        self.p['_sourceSyncMissingFields']=['history']
        sync=self.task['sourceSync']
        r.record_failure(c,self.p,sync,TimeoutError('history response lost'))
        r.record_failure(c,self.p,sync,c.ReviewError('SOURCE_IDENTITY_MISMATCH','changed binding'))
        self.assertIn('history response lost',sync['firstFailure']['originalError'])
        self.assertEqual(sync['latestFailure']['errorCode'],'SOURCE_IDENTITY_MISMATCH')
        self.assertEqual(sync['latestFailure']['unsyncedFields'],[{'fieldId':'history','name':'historyDetailTable'}])
        self.assertEqual(sync['status'],'blocked')
    def test_silent_history_loss_is_not_marked_synced(self):
        self.write.side_effect=lambda p,d,**kw:self.data.update({k:v for k,v in d.items() if k!='history'})
        with self.assertRaises(c.ReviewError) as err:self.sync()
        self.assertEqual(err.exception.code,'SOURCE_SYNC_SCHEMA_MISMATCH')
        self.assertEqual(self.p['_sourceSyncMissingFields'],['history'])
        self.assertNotEqual(self.task['sourceSync']['status'],'synced')
    def test_round_drift_after_main_write_stops_history(self):
        def write(p,d,**kw):self.data.update({k:v for k,v in d.items() if k!='history'});self.data['reviewCount']=2
        self.write.side_effect=write
        with self.assertRaises(c.ReviewError):self.sync()
        self.assertNotIn('history',self.data);self.assertEqual(self.write.call_count,1)


class DeliveryLeaseTests(unittest.TestCase):
    def test_connector_waits_for_server_todo_before_retrying_permission_read(self):
        events=[]
        with ExitStack() as stack:
            for name in ('require_formal_runtime_ready','prepare_north_america_image_only_payload','validate_payload','log_background','leave_request_once'):
                stack.enter_context(patch.object(c,name))
            stack.enter_context(patch.object(c,'enter_request_once',return_value=True))
            stack.enter_context(patch.object(c,'is_formal_no_text_body_outcome',return_value=False))
            stack.enter_context(patch.object(c,'idempotency_log_detail',return_value={}))
            stack.enter_context(patch.object(c,'wait_for_formal_source_actor',side_effect=lambda p:events.append('verified_todo')))
            stack.enter_context(patch.object(c,'is_formal_process_connector_trigger',return_value=True))
            def hydrate(p):
                events.append('source_read')
                if len(events)==1:raise c.ReviewError('HTTP_ERROR','没有权限')
            stack.enter_context(patch.object(c,'hydrate_formal_payload',side_effect=hydrate))
            stack.enter_context(patch.object(c,'build_idempotent_result_if_done',return_value={'recordId':'existing'}))
            c.formal_process_background_review_job({'requestId':'ordered-init'})
        self.assertEqual(events,['source_read','verified_todo','source_read'])
    def test_deterministic_state_and_actor_conflicts_do_not_retry(self):
        for code in ('FAILURE_RESULT_CHANGED','REFRESH_RECORD_CHANGED','SOURCE_ACTOR_TASK_CHANGED'):
            self.assertEqual(r.error_policy(c,c.ReviewError(code,'changed')),'blocked')
    def test_isolated_result_can_be_synced_without_approval_lease(self):
        sync={'requestId':'request','reviewCount':4,'sourceSnapshotSha256':'hash'}
        task={'sourceSync':sync,'leaseToken':'token','suppressWorkflow':True}
        fields=c.REVIEW_RECORD_FIELDS
        row={'recordId':'record','formData':{
            fields['flowActionPayload']:json.dumps(task),fields['flowLeaseUntil']:9999999999999,
            fields['flowActionStatus']:c.FLOW_COMPENSATION_STATUS_QUARANTINED}}
        with patch.object(c,'read_flow_compensation_record',return_value=row):
            c.verify_source_sync_lease({'_flowCompensationTask':task},'record','token')
            with self.assertRaises(c.ReviewError):
                c.verify_source_sync_lease({'_flowCompensationTask':task},'record','another')
            row['formData'][fields['flowActionPayload']]=json.dumps({**task,'sourceSync':{**sync,'reviewCount':5}})
            with self.assertRaises(c.ReviewError):
                c.verify_source_sync_lease({'_flowCompensationTask':task},'record','token')
    def test_blocked_delivery_is_never_presented_as_completed(self):
        for status in ('pending','blocked'):
            self.assertEqual(c.source_sync_result_status({'sourceSync':{'status':status}}),'source_sync_'+status)


if __name__=='__main__':unittest.main()
