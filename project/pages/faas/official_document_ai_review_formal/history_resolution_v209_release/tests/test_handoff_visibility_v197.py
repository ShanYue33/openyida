"""Dedicated handoff replay: real process shapes, no business or task writes."""
import json
from unittest.mock import patch

from test_immediate_flow import OfflineCase, core


PROCESS_ID = "test-process-instance"
AI_TASK = {
    "type": "TODO", "processInstanceId": PROCESS_ID, "taskId": "test-ai-task",
    "activityId": "node-ai-review", "showName": "AI智能审查",
    "operator": "883276204", "operatorUserId": "883276204",
    "operatorName": "数字员工", "activeTime": 1000,
}
HUMAN_TASK = {
    "type": "TODO", "processInstanceId": PROCESS_ID, "taskId": "test-human-task",
    "activityId": "sid-restartevent", "showName": "提交申请",
    "operator": "632580076", "operatorName": "发起人", "activeTime": 2000,
}


class HandoffVisibilityTests(OfflineCase):
    def setUp(self):
        super().setUp()
        self.payload = {
            "mode": "formal", "appType": "APP_EKXYKN76L2P8JTO8JDNM",
            "processInstanceId": PROCESS_ID, "sourceFormInstId": PROCESS_ID,
            "sourceFormUuid": "test-process-form", "userId": "883276204",
            "requestId": "dedicated-handoff-replay",
        }
        self.sleep = self.stack.enter_context(patch.object(core.time, "sleep"))
        self.mock("dingtalk_yida_openapi_context", return_value=(self.payload["appType"], "883276204", "test-token", "test-token"))
        self.mock("resolve_return_target_activity_id_from_records", return_value="sid-restartevent")
        self.mock("fetch_dingtalk_yida_process_instance", return_value={"processInstanceId": PROCESS_ID})
        self.mock("validate_process_context_for_source_writeback")

    def replay(self, snapshots):
        calls = self.mock("fetch_dingtalk_yida_operation_records", side_effect=[{"data": rows} for rows in snapshots])
        return calls

    def test_normal_ai_todo_appears(self):
        calls = self.replay([[AI_TASK]])
        core.wait_for_formal_source_actor(self.payload)
        self.assertEqual(calls.call_count, 1)
        self.assertEqual(self.payload["_sourceActorReady"]["taskId"], AI_TASK["taskId"])
        self.assertEqual(self.payload["_todoVisibilityTimeline"][0]["state"], "ai_todo_visible")
        self.sleep.assert_not_called()

    def test_delayed_ai_todo_appears_within_window(self):
        calls = self.replay([[], [], [AI_TASK]])
        core.wait_for_formal_source_actor(self.payload)
        self.assertEqual(calls.call_count, 3)
        self.assertEqual(self.sleep.call_count, 2)
        self.assertEqual([x["state"] for x in self.payload["_todoVisibilityTimeline"]],
                         ["not_visible", "not_visible", "ai_todo_visible"])

    def test_ai_todo_never_visible_is_bounded_and_incomplete(self):
        calls = self.replay([[] for _ in range(12)])
        with self.assertRaises(core.ReviewError) as raised:
            core.wait_for_formal_source_actor(self.payload)
        self.assertEqual(raised.exception.code, "SOURCE_ACTOR_NOT_READY")
        self.assertEqual(calls.call_count, 12)
        self.assertEqual(self.sleep.call_count, 11)
        self.assertEqual(len(self.payload["_todoVisibilityTimeline"]), 12)

    def test_redirect_during_wait_stops_without_touching_human_todo(self):
        calls = self.replay([[], [HUMAN_TASK]])
        with self.assertRaises(core.ReviewError) as raised:
            core.wait_for_formal_source_actor(self.payload)
        self.assertEqual(raised.exception.code, "SOURCE_ACTOR_TASK_CHANGED")
        self.assertEqual(calls.call_count, 2)
        self.assertEqual(self.sleep.call_count, 1)
        self.assertEqual(self.payload["_todoVisibilityTimeline"][-1]["state"], "other_task")
        self.assertEqual(self.payload["_todoVisibilityTimeline"][-1]["todos"][0]["activityId"], "sid-restartevent")

    def test_failure_writeback_clears_prior_round_current_display(self):
        fields = {
            "status": "status", "conclusion": "conclusion", "riskSummary": "riskSummary",
            "redCount": "redCount", "yellowCount": "yellowCount", "blueCount": "blueCount",
            "reviewTime": "reviewTime", "reviewCount": "reviewCount", "returnModifyCount": "returnModifyCount",
            "recordId": "recordId", "detailTable": "detailTable", "historyDetailTable": "historyDetailTable",
            "detailIssueTitle": "detailIssueTitle", "detailRiskLevel": "detailRiskLevel",
            "detailRule": "detailRule",
        }
        self.mock("get_form_config", return_value=fields)
        result = core.update_formal_failure(
            {"sourceFormUuid": "FORM-B551A8423BFA4764AC97AF04C2E57A43U3M4"},
            {"riskSummary": "handoff incomplete", "reviewConclusion": "待确认", "details": []},
            3, 0, record_id="test-round-3", now_ms=3000, build_only=True,
        )
        self.assertEqual(len(result[fields["detailTable"]]), 1)
        self.assertEqual(result[fields["detailTable"]][0][fields["detailIssueTitle"]],
                         "本轮审查未完成，暂无生效明细（系统提示）")
        self.assertTrue(core.failure_no_current_notice_matches(result[fields["detailTable"]], fields))
        self.assertEqual(result[fields["yellowCount"]], 0)
        self.assertEqual(result[fields["status"]], "审查失败")
        self.assertNotIn(fields["historyDetailTable"], result)

    def test_redirected_task_is_quarantined_before_outbox_claim(self):
        fields = core.REVIEW_RECORD_FIELDS
        task = {
            "processInstanceId": PROCESS_ID, "sourceFormInstId": PROCESS_ID,
            "sourceFormUuid": "test-process-form", "routeDecision": "manual_review",
            "taskSnapshotMode": "discover_current_digital_ai_todo",
            "sourceSync": {"status": "synced"},
        }
        data = {
            fields["flowActionStatus"]: core.FLOW_COMPENSATION_STATUS_RETRY,
            fields["flowActionPayload"]: json.dumps(task),
            fields["flowRetryCount"]: 6,
            fields["flowNextRetryAt"]: 0,
            fields["flowLeaseUntil"]: 0,
        }
        self.mock("read_flow_compensation_record", return_value={"recordId": "test-central", "formData": data})
        self.mock("normalized_flow_compensation_status", return_value=core.FLOW_COMPENSATION_STATUS_RETRY)
        self.mock("resolve_current_todo_context", side_effect=lambda p, *_: p.update(
            _currentTodoVisibility={"state": "other_task", "todos": [HUMAN_TASK]}) or {})
        quarantine = self.mock("quarantine_flow_compensation", return_value={"outcome": "quarantined"})
        action = self.mock("safe_complete_flow_task")
        result = core.compensate_flow_record_by_id(self.payload, "test-central")
        self.assertEqual(result["outcome"], "quarantined", result)
        self.assertEqual(quarantine.call_count, 1)
        action.assert_not_called()

    def test_new_failure_task_does_not_schedule_redirected_human_todo(self):
        payload = dict(self.payload)
        self.mock("review_source_snapshot", return_value={"sha256": "test-snapshot"})
        self.mock("resolve_current_todo_context", side_effect=lambda p, *_: p.update(
            _currentTodoVisibility={"state": "other_task", "todos": [HUMAN_TASK]}) or {})
        core.prepare_flow_compensation_task(payload, {"reviewConclusion": "待确认"},
                                            "manual_review", "审查失败待人工核对", 3)
        task = payload["_flowCompensationTask"]
        self.assertEqual(task["status"], core.FLOW_COMPENSATION_STATUS_QUARANTINED)
        self.assertEqual(task["initialGuard"], "current_todo_moved_to_another_task")
        self.assertNotIn("taskId", task)


if __name__ == "__main__":
    import unittest
    unittest.main()
