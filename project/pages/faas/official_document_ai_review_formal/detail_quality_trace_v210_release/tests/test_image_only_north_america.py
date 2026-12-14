"""Offline checks for the North America image-body pilot."""

import os
from pathlib import Path
import socket
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
with patch.dict(os.environ, {"FLOW_TEST_CORE_BASE": os.environ.get("FLOW_TEST_CORE_BASE", str(BASE))}):
    import test_immediate_flow as loaded

core = loaded.core


def no_network(*args, **kwargs):
    raise AssertionError("Image pilot test attempted network access")


class ImageOnlyNorthAmericaTests(unittest.TestCase):
    def setUp(self):
        self.network = patch.object(socket.socket, "connect", no_network)
        self.network.start()
        self.addCleanup(self.network.stop)

    def payload(self, body=None, text=""):
        return {
            "mode": "formal",
            "sourceFormUuid": core.IMAGE_ONLY_NA_FORM_UUID,
            "sourceFormInstId": "FORM-INSTANCE-1",
            "processInstanceId": "PROCESS-1",
            "documentTitle": "关于北美项目改造的请示",
            "bodyText": text,
            "_bodyRichText": body if body is not None else ["p", {}, ["img", {"src": "https://example.invalid/a.png"}]],
            "_sourceFormData": {},
        }

    def test_detects_only_target_form_with_image_and_no_body_text(self):
        self.assertTrue(core.is_north_america_image_only_body(self.payload()))
        self.assertTrue(core.is_north_america_image_only_body(self.payload("<p><img src='x'></p>")))
        self.assertFalse(core.is_north_america_image_only_body(self.payload(text="正文有文字")))
        other = self.payload()
        other["sourceFormUuid"] = "FORM-OTHER"
        self.assertFalse(core.is_north_america_image_only_body(other))

    def test_first_image_submission_returns_and_uses_title_only(self):
        payload = self.payload()
        with patch.object(core, "previous_image_only_task", return_value={}), \
                patch.object(core, "call_decision_item_assistant_safely", return_value={"success": False}) as assistant:
            self.assertEqual(core.prepare_north_america_image_only_payload(payload), "return")
            result = core.build_north_america_image_only_result(payload)
        self.assertEqual(result["documentSummary"], payload["documentTitle"])
        self.assertEqual(result["redCount"], 0)
        self.assertEqual(result["details"], [])
        self.assertIn(payload["documentTitle"], assistant.call_args.args[1])
        self.assertNotIn("https://example.invalid", assistant.call_args.args[1])

    def test_resubmission_requires_a_new_digital_ai_task(self):
        payload = self.payload()
        old = {"taskId": "OLD-TASK", "imageOnlyMode": "return"}
        current = {"taskId": "NEW-TASK"}
        with patch.object(core, "previous_image_only_task", return_value=old), \
                patch.object(core, "resolve_current_todo_context", return_value=current), \
                patch.object(core, "todo_context_is_digital_employee_ai_review", return_value=True), \
                patch.object(core, "call_decision_item_assistant_safely", side_effect=AssertionError("model called")):
            self.assertEqual(core.prepare_north_america_image_only_payload(payload), "confirmed")
            result = core.build_north_america_image_only_result(payload)
        self.assertEqual(result["reviewConclusion"], "待确认")
        self.assertNotIn("_decisionItemResult", payload)
        self.assertEqual(payload["_imageOnlyPreviousTaskId"], "OLD-TASK")

    def test_same_task_or_human_task_cannot_confirm(self):
        for current, digital in [({"taskId": "OLD-TASK"}, True), ({"taskId": "HUMAN-TASK"}, False)]:
            with self.subTest(current=current):
                with patch.object(core, "previous_image_only_task", return_value={"taskId": "OLD-TASK"}), \
                        patch.object(core, "resolve_current_todo_context", return_value=current), \
                        patch.object(core, "todo_context_is_digital_employee_ai_review", return_value=digital):
                    with self.assertRaises(core.ReviewError) as error:
                        core.prepare_north_america_image_only_payload(self.payload())
                    self.assertEqual(error.exception.code, "IMAGE_RESUBMIT_UNVERIFIED")

    def test_previous_pending_return_cannot_start_another_round(self):
        payload = self.payload()
        fields = {"recordId": "record-field"}
        data = {
            core.REVIEW_RECORD_FIELDS["sourceFormUuid"]: core.IMAGE_ONLY_NA_FORM_UUID,
            core.REVIEW_RECORD_FIELDS["sourceInstanceId"]: payload["sourceFormInstId"],
            core.REVIEW_RECORD_FIELDS["flowActionPayload"]: '{"imageOnlyMode":"return","routeDecision":"return_to_drafter","taskId":"OLD-TASK"}',
            core.REVIEW_RECORD_FIELDS["flowActionStatus"]: "FLOW_PENDING",
        }
        payload["_sourceFormData"] = {"record-field": "RECORD-1"}
        with patch.object(core, "get_form_config", return_value=fields), \
                patch.object(core, "fetch_dingtalk_yida_form_instance_by_id", return_value={"formUuid": core.REVIEW_RECORD_FORM_UUID}) as fetch, \
                patch.object(core, "extract_source_form_data", return_value=data):
            with self.assertRaises(core.ReviewError) as error:
                core.previous_image_only_task(payload)
        self.assertEqual(error.exception.code, "IMAGE_PRIOR_ACTION_PENDING")
        self.assertEqual(fetch.call_args.args[0]["sourceFormUuid"], core.REVIEW_RECORD_FORM_UUID)
        self.assertEqual(payload["sourceFormUuid"], core.IMAGE_ONLY_NA_FORM_UUID)

    def test_previous_success_uses_select_option_id_not_localized_label(self):
        payload = self.payload()
        fields = {"recordId": "record-field"}
        status = core.REVIEW_RECORD_FIELDS["flowActionStatus"]
        expected = {"imageOnlyMode": "return", "routeDecision": "return_to_drafter", "taskId": "OLD-TASK"}
        data = {
            core.REVIEW_RECORD_FIELDS["sourceFormUuid"]: core.IMAGE_ONLY_NA_FORM_UUID,
            core.REVIEW_RECORD_FIELDS["sourceInstanceId"]: payload["sourceFormInstId"],
            core.REVIEW_RECORD_FIELDS["flowActionPayload"]: '{"imageOnlyMode":"return","routeDecision":"return_to_drafter","taskId":"OLD-TASK"}',
            status: "补偿成功",
            status + "_id": "FLOW_SUCCEEDED",
        }
        payload["_sourceFormData"] = {"record-field": "RECORD-1"}
        with patch.object(core, "get_form_config", return_value=fields), \
                patch.object(core, "fetch_dingtalk_yida_form_instance_by_id", return_value={"formUuid": core.REVIEW_RECORD_FORM_UUID}), \
                patch.object(core, "extract_source_form_data", return_value=data):
            self.assertEqual(core.previous_image_only_task(payload), expected)

    def test_image_return_uses_workflow_route_without_red_risk_or_return_counter(self):
        payload = self.payload()
        payload.update({"requestId": "OFFLINE-IMAGE", "_imageOnlyMode": "return"})
        parsed = {
            "reviewConclusion": "待确认", "documentSummary": payload["documentTitle"],
            "riskSummary": core.IMAGE_ONLY_RETURN_SUMMARY,
            "redCount": 0, "yellowCount": 0, "blueCount": 0, "details": [],
        }
        with patch.object(core, "assert_live_review_source_unchanged"), \
                patch.object(core, "normalize_parsed_review_details", return_value=[]), \
                patch.object(core, "ensure_document_summary"), \
                patch.object(core, "apply_issue_group_presentation", return_value=[]), \
                patch.object(core, "prepare_flow_compensation_task", side_effect=lambda p,*a: p.update(_flowCompensationTask={})) as prepare, \
                patch.object(core, "create_review_record", return_value="RECORD-1"), \
                patch.object(core, "safe_reconcile_review_detail_resolution", return_value=""), \
                patch.object(core, "update_formal_success", return_value={}) as update, \
                patch.object(core, 'save_source_sync_task'), \
                patch.object(core, 'synchronize_source_result'), \
                patch.object(core, "notify_formal_review_result", return_value=""), \
                patch.object(core, "safe_write_flow_diagnostics", return_value=""):
            result = core.persist_success(payload, parsed, 1, 0)
        self.assertEqual(result["routeDecision"], "return_to_drafter")
        self.assertEqual(prepare.call_args.args[2], "return_to_drafter")
        self.assertEqual(update.call_args.args[5], 0)
        self.assertEqual(parsed["redCount"], 0)


if __name__ == "__main__":
    unittest.main()
