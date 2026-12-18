import copy,json,sys,unittest
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import review_core as c

class RefreshReplayTests(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        self.fields={k:k for k in ('recordId','reviewCount','status','reviewTime')}
        self.before={'recordId':'old','reviewCount':3,'status':'审查完成','reviewTime':1}
        self.current={**self.before,'recordId':'new','reviewCount':4,'reviewTime':2}
        self.sync={'status':'synced','reviewCount':4,'data':c.source_sync_pack({'before':self.before})}
        self.request=dict(expectedRecordId='old',expectedReviewCount=3,expectedSourceSnapshotSha256='hash',sourceFormUuid='F',sourceFormInstId='I',processInstanceId='I',requestId='same')
        for n in ('require_formal_runtime_ready',):self.stack.enter_context(patch.object(c,n))
        self.stack.enter_context(patch.object(c.source_recovery,'verify'))
        self.stack.enter_context(patch.object(c,'hydrate_formal_payload',side_effect=lambda p:p.update(_sourceFormData=copy.deepcopy(self.current),_reviewSourceHash='hash')))
        self.stack.enter_context(patch.object(c,'get_form_config',return_value=self.fields))
        self.stack.enter_context(patch.object(c,'find_same_submission_record',side_effect=lambda p:{'formInstId':'new','formData':{c.REVIEW_RECORD_FIELDS['reviewStatus']:'审查完成',c.REVIEW_RECORD_FIELDS['flowActionPayload']:json.dumps({'sourceSync':self.sync})}}))
        for n in ('run_ai_review_pipeline','create_review_record','update_source_record','complete_flow_task'):
            self.stack.enter_context(patch.object(c,n,side_effect=AssertionError('Replay must not call '+n)))
    def test_replay_after_link_advanced_reuses_saved_record(self):
        result=c.refresh_result_only(self.request)
        self.assertTrue(result['idempotent']);self.assertEqual(result['recordId'],'new');self.assertEqual(result['status'],'completed')
    def test_replay_preserves_pending_and_blocked_status(self):
        for status in ('pending','blocked'):
            self.sync['status']=status
            self.assertEqual(c.refresh_result_only(self.request)['status'],'source_sync_'+status)
    def test_new_round_rejects_replay(self):
        self.current['reviewCount']=5
        with self.assertRaises(c.ReviewError):c.refresh_result_only(self.request)
    def test_unrelated_record_rejects_replay(self):
        self.current['recordId']='unrelated'
        with self.assertRaises(c.ReviewError):c.refresh_result_only(self.request)
    def test_original_source_hash_change_rejects_replay(self):
        self.request['expectedSourceSnapshotSha256']='another'
        with self.assertRaises(c.ReviewError):c.refresh_result_only(self.request)

if __name__=='__main__':unittest.main()
