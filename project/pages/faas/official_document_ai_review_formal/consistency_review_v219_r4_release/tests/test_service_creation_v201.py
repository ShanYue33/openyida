"""Central record API identity is independent of employee permissions."""
import copy
import os
from unittest.mock import patch
from test_immediate_flow import OfflineCase, core as c

class ServiceCreationTests(OfflineCase):
    def test_create_uses_service_and_keeps_business_initiator_in_both_modes(self):
        for mode in ('formal','trial'):
            with self.subTest(mode=mode):
                p={'mode':mode,'appType':'APP-test','requestId':'unit-test',
                   'initiatorUserId':'ordinary-employee','initiatorDeptName':'技术部',
                   'writeUserId':'untrusted-caller','documentTitle':'单元测试'}
                with patch.dict(os.environ,{'YIDA_WRITE_USER_ID':'883276204'}), \
                     patch.object(c,'get_form_config',return_value={'sourceForm':'测试表单'}), \
                     patch.object(c,'dingtalk_yida_batch_save_form_instances',return_value={'result':['record-1']}) as save:
                    c.create_review_record(p,{'reviewConclusion':'通过','details':[]},123,'审查完成',1)
                actor,table,rows,_=save.call_args.args
                self.assertEqual(actor['writeUserId'],'883276204')
                self.assertTrue(actor['_centralRecordWrite'])
                self.assertEqual(rows[0][c.REVIEW_RECORD_FIELDS['reviewer']],['ordinary-employee'])
                self.assertEqual(p['writeUserId'],'untrusted-caller')
                self.assertEqual(p['initiatorUserId'],'ordinary-employee')

    def test_trial_caller_cannot_override_service_or_mutate_payload(self):
        p={'mode':'trial','writeUserId':'caller','initiatorUserId':'employee'}
        before=copy.deepcopy(p)
        with patch.dict(os.environ,{'YIDA_WRITE_USER_ID':'883276204'}):
            q=c.review_record_write_payload(p)
        self.assertEqual(q['writeUserId'],'883276204')
        self.assertEqual(p,before)

    def test_missing_dedicated_writer_has_no_initiator_or_generic_fallback(self):
        for mode in ('formal','trial'):
            with self.subTest(mode=mode), patch.dict(os.environ,{'YIDA_WRITE_USER_ID':'','YIDA_USER_ID':'generic'}):
                with self.assertRaises(c.ReviewError):
                    c.review_record_write_payload({'mode':mode,'initiatorUserId':'employee','writeUserId':'caller'})
