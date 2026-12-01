"""Frozen QS-0093 replay; all network and workflow mutations intercepted."""
import copy
import json
from pathlib import Path
from unittest.mock import patch
from test_immediate_flow import OfflineCase, core

ROOT = Path(__file__).resolve().parents[6]
EVIDENCE = ROOT / 'project/.cache/openyida/flow-handoff-v190-2026-10-22/before'


class ImageHandoffTests(OfflineCase):
    def setUp(self):
        super().setUp()
        self.p = {'sourceFormUuid': core.IMAGE_ONLY_NA_FORM_UUID,
                  'bodyText': '', '_bodyRichText': '<p><img src="image"></p>'}
        self.mock('previous_image_only_task', return_value={'taskId': 'OLD'})
        self.sleep = self.stack.enter_context(patch.object(core.time, 'sleep'))
        self.todo = {'taskId': 'NEW', 'taskName': 'AI助理审查', 'operatorName': '数字员工',
                     'userId': '883276204', 'operatorUserId': '883276204'}

    def test_new_todo_becomes_visible_after_handoff(self):
        resolve = self.mock('resolve_current_todo_context', side_effect=[{}, {}, self.todo])
        self.assertEqual(core.prepare_north_america_image_only_payload(self.p), 'confirmed')
        self.assertEqual(resolve.call_count, 3)
        self.assertEqual(self.sleep.call_count, 2)
        self.assertEqual(self.p['_imageOnlyCurrentTaskId'], 'NEW')

    def test_permanently_missing_todo_has_bounded_wait(self):
        resolve = self.mock('resolve_current_todo_context', return_value={})
        with self.assertRaises(core.ReviewError) as err:
            core.prepare_north_america_image_only_payload(self.p)
        self.assertEqual(err.exception.code, 'IMAGE_RESUBMIT_UNVERIFIED')
        self.assertEqual(resolve.call_count, 12)
        self.assertEqual(self.sleep.call_count, 11)

    def test_visible_human_is_never_retried_or_confirmed(self):
        self.mock('resolve_current_todo_context', return_value=dict(self.todo, userId='HUMAN', operatorUserId='HUMAN', taskName='审核'))
        with self.assertRaises(core.ReviewError):
            core.prepare_north_america_image_only_payload(self.p)
        self.sleep.assert_not_called()

    def test_visible_old_task_is_not_a_resubmission(self):
        self.mock('resolve_current_todo_context', return_value=dict(self.todo, taskId='OLD'))
        with self.assertRaises(core.ReviewError):
            core.prepare_north_america_image_only_payload(self.p)
        self.sleep.assert_not_called()


class FailedResultHandoffTests(OfflineCase):
    def setUp(self):
        super().setUp()
        self.source = json.loads((EVIDENCE/'source.json').read_text('utf-8'))
        rows = json.loads((EVIDENCE/'central.json').read_text('utf-8'))
        self.record = next(x for x in rows if x['formInstId']=='FINST-GB866AC1PH9AY1Y9I4OCS7BD4RWF3EGIP5JVMMM8')
        self.rid = self.record['formInstId']
        self.central = self.record.get('formData') or self.record['data']
        self.task = core.parse_flow_compensation_task(self.central)
        self.payload = {'mode':'formal', 'sourceFormUuid':self.task['sourceFormUuid'],
                        'sourceFormInstId':self.task['sourceFormInstId'], 'processInstanceId':self.task['processInstanceId']}
        self.fields = core.get_form_config(self.payload)
        self.fetch = self.mock('fetch_dingtalk_yida_form_instance_by_id', side_effect=lambda *a:copy.deepcopy(self.source))

    def check(self):
        return core.verify_flow_compensation_source_writeback(self.payload, self.task, self.rid, self.central)

    def test_frozen_failed_result_can_go_to_human_without_result_edit(self):
        before = copy.deepcopy((self.source, self.central))
        self.assertEqual(self.check(), '')
        self.assertEqual((self.source, self.central), before)
        self.assertEqual(self.source['data'][self.fields['status']], '审查失败')

    def test_missing_central_evidence_does_not_allow_failure(self):
        self.assertTrue(core.verify_flow_compensation_source_writeback(self.payload, self.task, self.rid))

    def test_failed_source_never_allows_pass_or_return_route(self):
        for route in ('pass_to_review','return_to_drafter',''):
            with self.subTest(route=route):
                self.task['routeDecision'] = route
                self.assertTrue(self.check())

    def test_central_identity_status_result_mismatch_blocks(self):
        for k in ('sourceInstanceId','sourceFormUuid','reviewStatus','reviewConclusion','riskSummary','redCount','yellowCount','blueCount','reviewCount'):
            with self.subTest(field=k):
                field = core.REVIEW_RECORD_FIELDS[k];old=self.central.get(field)
                self.central[field] = 99 if k.endswith('Count') else 'changed'
                self.assertTrue(self.check())
                self.central[field] = old

    def test_source_result_mismatch_blocks(self):
        for k in ('recordId','conclusion','riskSummary','redCount','yellowCount','blueCount','reviewCount'):
            with self.subTest(field=k):
                field=self.fields[k];old=self.source['data'].get(field)
                self.source['data'][field]=99 if k.endswith('Count') else 'changed'
                self.assertTrue(self.check())
                self.source['data'][field]=old

    def test_unverified_or_mismatched_sync_blocks(self):
        original=copy.deepcopy(self.task)
        for key,value in (('status','pending'),('status','blocked'),('sourceSnapshotSha256','wrong'),('reviewCount',99)):
            with self.subTest(key=key,value=value):
                self.task=copy.deepcopy(original);self.task['sourceSync'][key]=value
                self.assertTrue(self.check())
        self.task=copy.deepcopy(original);self.task.pop('sourceSnapshotSha256')
        self.assertTrue(self.check())

    def dispatch(self, human=False, changed=False, completed=False):
        todo=dict(self.task, taskId='98895782266', userId='883276204', operatorUserId='883276204', taskName='AI助理审查')
        if human:todo.update(taskId='HUMAN',userId='HUMAN',operatorUserId='HUMAN',operatorName='人工审核人',taskName='审核')
        if changed:
            source_fields=core.get_source_field_config(self.payload)
            self.source['data'][source_fields['documentTitle']]='原文已变'
        self.mock('verify_flow_compensation_lease', return_value='')
        self.mock('resolve_current_todo_context', return_value=todo)
        self.mock('find_completed_flow_operation_id',side_effect=['ALREADY-DONE'] if completed else ['', 'VERIFIED-DIGITAL-ACTION'])
        self.mock('update_flow_compensation_record')
        action=self.mock('safe_complete_flow_task',return_value='')
        result=core.execute_claimed_flow_compensation({},self.rid,self.central,self.task)
        return result,action

    def test_full_frozen_dispatch_keeps_failure_and_manual_review_remark(self):
        before=copy.deepcopy((self.source,self.central))
        result,action=self.dispatch()
        self.assertEqual(result['outcome'],'succeeded',result)
        self.assertEqual(action.call_count,1)
        self.assertEqual(action.call_args.args[1],'manual_review')
        self.assertIn('审查失败',action.call_args.args[2])
        self.assertEqual((self.source,self.central),before)

    def test_changed_authored_content_blocks_dispatch(self):
        result,action=self.dispatch(changed=True)
        self.assertEqual(result['outcome'],'quarantined',result)
        action.assert_not_called()

    def test_human_todo_blocks_dispatch(self):
        result,action=self.dispatch(human=True)
        self.assertEqual(result['outcome'],'quarantined',result)
        action.assert_not_called()

    def test_duplicate_completed_dispatch_has_no_second_action(self):
        result,action=self.dispatch(completed=True)
        self.assertEqual(result['outcome'],'succeeded',result)
        action.assert_not_called()
