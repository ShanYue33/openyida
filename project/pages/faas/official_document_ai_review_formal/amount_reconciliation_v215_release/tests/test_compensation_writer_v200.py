"""Compensation edits use a service actor, independent of record ownership."""
import copy
import json
import os
import unittest
from unittest.mock import patch
from test_immediate_flow import OfflineCase, core as c

class CompensationWriterTests(OfflineCase):
    def test_existing_creator_and_caller_cannot_override_service_writer(self):
        p={'mode':'formal','appType':'APP-test','recordWriteUserId':'creator',
           'writeUserId':'caller','userId':'caller','_flowCompensationTask':{'recordWriteUserId':'creator'}}
        before=copy.deepcopy(p)
        with patch.dict(os.environ,{'YIDA_WRITE_USER_ID':'883276204'}), \
             patch.object(c,'get_dingtalk_access_token',return_value='offline'), \
             patch.object(c,'dingtalk_yida_openapi_request',return_value={}) as request:
            c.update_flow_compensation_record(p,'record-1',{'flowLastError':'','flowLeaseUntil':123})
        args=request.call_args.args
        self.assertEqual(args[3]['userId'],'883276204')
        self.assertEqual(args[3]['formInstanceId'],'record-1')
        self.assertEqual(set(json.loads(args[3]['updateFormDataJson'])),
                         {c.REVIEW_RECORD_FIELDS['flowLastError'],c.REVIEW_RECORD_FIELDS['flowLeaseUntil']})
        self.assertEqual(p,before)

    def test_pending_sync_receipt_uses_service_despite_historical_creator(self):
        p={'mode':'formal','_flowCompensationTask':{'recordWriteUserId':'creator','sourceSync':{'status':'pending'}}}
        with patch.dict(os.environ,{'YIDA_WRITE_USER_ID':'883276204'}), \
             patch.object(c,'get_dingtalk_access_token',return_value='offline'), \
             patch.object(c,'dingtalk_yida_openapi_request',return_value={}) as request:
            c.save_source_sync_task(p,'record-1',flowLeaseUntil=123)
        body=request.call_args.args[3]
        self.assertEqual(body['userId'],'883276204')
        saved=json.loads(json.loads(body['updateFormDataJson'])[c.REVIEW_RECORD_FIELDS['flowActionPayload']])
        self.assertEqual(saved['recordWriteUserId'],'creator')

    def test_missing_service_writer_fails_before_network_without_owner_fallback(self):
        with patch.dict(os.environ,{'YIDA_WRITE_USER_ID':''}), \
             patch.object(c,'dingtalk_yida_openapi_request') as request:
            with self.assertRaises(c.ReviewError) as exc:
                c.update_flow_compensation_record({'recordWriteUserId':'creator','writeUserId':'caller'},'r',{'flowLastError':'x'})
            self.assertEqual(exc.exception.code,'FLOW_COMPENSATION_WRITER_MISSING')
            request.assert_not_called()

    def test_formal_creation_keeps_initiator_attribution(self):
        p={'mode':'formal','initiatorUserId':'creator'}
        with patch.dict(os.environ,{'YIDA_WRITE_USER_ID':'883276204'}):
            actual=c.review_record_write_payload(p)
        self.assertEqual(actual['writeUserId'],'883276204')
        self.assertEqual(actual['initiatorUserId'],'creator')
        self.assertNotIn('writeUserId',p)

    def test_history_subtable_delivery_uses_service_for_readonly_creator(self):
        p={'mode':'formal','appType':'APP-test','initiatorUserId':'creator','writeUserId':'creator'}
        with patch.dict(os.environ,{'YIDA_WRITE_USER_ID':'883276204'}), \
             patch.object(c,'get_dingtalk_access_token',return_value='offline'), \
             patch.object(c,'dingtalk_yida_openapi_request',return_value={}) as request:
            c.update_review_record_detail_subtable(p,'record-1',[],raw_pilot=True)
        self.assertEqual(request.call_args.args[3]['userId'],'883276204')
        self.assertEqual(p['initiatorUserId'],'creator')

    def test_saved_record_main_field_update_uses_service(self):
        p={'mode':'formal','appType':'APP-test','initiatorUserId':'creator','writeUserId':'creator'}
        with patch.dict(os.environ,{'YIDA_WRITE_USER_ID':'883276204'}), \
             patch.object(c,'get_dingtalk_access_token',return_value='offline'), \
             patch.object(c,'dingtalk_yida_openapi_request',return_value={}) as request:
            c.update_trial_review_record(p,'record-1',{c.REVIEW_RECORD_FIELDS['reviewStatus']:'审查完成'})
        self.assertEqual(request.call_args.args[3]['userId'],'883276204')

if __name__=='__main__':unittest.main()
