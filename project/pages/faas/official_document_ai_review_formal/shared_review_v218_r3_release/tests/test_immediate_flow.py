"""Offline dispatch/TOCTOU regression tests; no network or real workflow writes.

Run with Python directly. FLOW_TEST_CORE_BASE can point to the downloaded v167
baseline to reproduce the two pre-existing final-action race conditions.
"""
import copy
from contextlib import ExitStack
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "dispatch_worker_tests", BASE.parent / "flow_snapshot_v161/tests/test_flow_snapshot.py"
)
worker = importlib.util.module_from_spec(spec)
original_connect = socket.socket.connect
with patch.dict(os.environ, {"FLOW_TEST_CORE_BASE": os.environ.get("FLOW_TEST_CORE_BASE", str(BASE))}):
    try:
        spec.loader.exec_module(worker)
    finally:
        socket.socket.connect = original_connect
core = worker.core


def no_network(*args, **kwargs):
    raise AssertionError("Offline regression test attempted network access")


class OfflineCase(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(socket.socket, "connect", no_network))
        self.stack.enter_context(patch.object(socket.socket, "connect_ex", no_network))
        self.stack.enter_context(patch.dict(os.environ, {
            "YIDA_WRITE_ENABLED": "true", "DINGTALK_NOTIFY_ENABLED": "false",
            "YIDA_SYSTEM_TOKEN": "offline-token", "YIDA_DIGITAL_EMPLOYEE_USER_IDS": "883276204",
        }))
        self.stack.enter_context(patch.object(core, "dingtalk_yida_openapi_request", side_effect=no_network))

    def mock(self, name, **kwargs):
        return self.stack.enter_context(patch.object(core, name, **kwargs))

    def fixture(self, document="2026-虹新-TY-0412"):
        return copy.deepcopy(worker.FlowSnapshotTests().fixture(document))

    def action_payload(self):
        f = self.fixture()
        payload = dict(f[3], mode="formal", flowTaskUserId="883276204")
        core.apply_current_todo_context(payload, f[4])
        return payload, f[4]


class FinalActionIdentityTests(OfflineCase):
    def test_final_resolve_cannot_complete_a_new_ai_round(self):
        payload, original = self.action_payload()
        newer = dict(original, taskId="NEW-AI-ROUND-TASK")
        self.mock("ensure_flow_runtime_context")
        self.mock("resolve_current_todo_context", return_value=newer)
        agree = self.mock("execute_pass_flow_task", return_value="")
        warning = core.complete_flow_task(payload, "pass_to_review", "saved remark")
        self.assertTrue(warning, "Changing to a new AI task must fail closed")
        agree.assert_not_called()

    def test_final_resolve_cannot_complete_a_human_task(self):
        payload, original = self.action_payload()
        human = dict(original, taskId="HUMAN-TASK", taskName="批准", operatorName="人工审批人",
                     userId="HUMAN", operatorUserId="HUMAN", taskUserId="HUMAN")
        self.mock("ensure_flow_runtime_context")
        self.mock("resolve_current_todo_context", return_value=human)
        agree = self.mock("execute_pass_flow_task", return_value="")
        self.assertTrue(core.complete_flow_task(payload, "pass_to_review", "saved remark"))
        agree.assert_not_called()

    def test_same_ai_identity_can_complete_once(self):
        payload, original = self.action_payload()
        self.mock("ensure_flow_runtime_context")
        self.mock("resolve_current_todo_context", return_value=original)
        agree = self.mock("execute_pass_flow_task", return_value="")
        self.assertEqual(core.complete_flow_task(payload, "pass_to_review", "saved remark"), "")
        agree.assert_called_once()
        self.assertEqual(agree.call_args.args[2], "saved remark")

    def test_return_context_refresh_cannot_restart_a_human_task(self):
        payload, original = self.action_payload()
        original["targetActivityId"] = "DRAFTER"
        human = dict(original, taskId="HUMAN-TASK", taskName="批准", operatorName="人工审批人",
                     userId="HUMAN", operatorUserId="HUMAN", taskUserId="HUMAN")
        self.mock("resolve_current_todo_context", return_value=human)
        restart = self.mock("dingtalk_yida_restart_instance",
                            side_effect=[RuntimeError("not current approver"), ""])
        warning = core.return_flow_task(payload, "saved red-risk remark", original)
        self.assertTrue(warning, "Retry must reject changed human identity")
        self.assertEqual(restart.call_count, 1, "No retry request may reach the human TODO")

    def test_return_context_refresh_cannot_restart_new_ai_round(self):
        payload, original = self.action_payload()
        original["targetActivityId"] = "DRAFTER"
        self.mock("resolve_current_todo_context", return_value=dict(original, taskId="NEW-AI-ROUND"))
        restart = self.mock("dingtalk_yida_restart_instance",
                            side_effect=[RuntimeError("not current approver"), ""])
        self.assertTrue(core.return_flow_task(payload, "saved red-risk remark", original))
        self.assertEqual(restart.call_count, 1)

    def test_pass_checks_pinned_lease_at_the_final_post_boundary(self):
        payload, original = self.action_payload()
        payload["_flowCompensationLease"] = {"recordId": "R", "leaseToken": "OWN"}
        self.mock("dingtalk_yida_flow_action_context", return_value=("APP", "883276204", "offline", "offline"))
        lease = self.mock("verify_flow_compensation_lease", return_value="lease taken by another worker")
        post = self.mock("dingtalk_yida_openapi_request", side_effect=AssertionError("Lost lease must block POST"))
        warning = core.execute_pass_flow_task(payload, "pass_to_review", "saved remark", original)
        self.assertIn("lease", warning)
        lease.assert_called_once()
        post.assert_not_called()

    def test_return_refresh_rechecks_lease_even_when_ai_identity_is_unchanged(self):
        payload, original = self.action_payload()
        original["targetActivityId"] = "DRAFTER"
        payload["_flowCompensationLease"] = {"recordId": "R", "leaseToken": "OWN"}
        self.mock("resolve_current_todo_context", return_value=original)
        lease = self.mock("verify_flow_compensation_lease", side_effect=["", "lease expired"])
        restart = self.mock("dingtalk_yida_restart_instance",
                            side_effect=[RuntimeError("not current approver"), ""])
        self.assertIn("lease", core.return_flow_task(payload, "saved remark", original))
        self.assertEqual(lease.call_count, 2)
        self.assertEqual(restart.call_count, 1)

    def test_restart_network_retry_rechecks_lease_before_a_second_post(self):
        payload, original = self.action_payload()
        payload["_flowPinnedIdentity"] = core.flow_task_identity(original)
        payload["_flowCompensationLease"] = {"recordId": "R", "leaseToken": "OWN"}
        self.mock("get_dingtalk_access_token", return_value="offline-access-token")
        self.mock("resolve_return_target_activity_id", return_value="DRAFTER")
        lease = self.mock("verify_flow_compensation_lease", side_effect=["", "lease lost during HTTP retry"])
        post = self.mock("http_post", side_effect=RuntimeError("simulated connection interruption"))
        self.stack.enter_context(patch.object(core.time, "sleep"))
        with self.assertRaises(core.ReviewError) as caught:
            core.dingtalk_yida_restart_instance(payload, original["taskId"], original["processInstanceId"],
                original["currentActivityId"], original["userId"], "offline", "saved red remark")
        self.assertEqual(caught.exception.code, "FLOW_LEASE_LOST")
        self.assertEqual(lease.call_count, 2)
        post.assert_called_once()


class PersistenceDispatchTests(OfflineCase):
    def prepare_persistence(self, mode="formal", red=0, yellow=0):
        f = self.fixture("2026-虹网-QS-1887")
        payload = dict(f[3], mode=mode, requestId="OFFLINE-REQUEST", appType=core.APP_TYPE_DEFAULT)
        parsed = {"parseSuccess": True, "reviewConclusion": "审查通过", "riskSummary": "合成审查意见",
                  "redCount": red, "yellowCount": yellow, "blueCount": 0, "details": [],
                  "documentSummary": "合成摘要"}
        for name in ("apply_deterministic_reviews", "apply_final_source_boundary",
                     "assert_live_review_source_unchanged", "normalize_parsed_review_details",
                     "ensure_document_summary", "apply_generated_document_summary"):
            self.mock(name)
        self.mock("resolve_current_todo_context", return_value=f[4])
        self.mock("safe_reconcile_review_detail_resolution", return_value="")
        self.mock("safe_write_flow_diagnostics", return_value="")
        self.mock("build_decision_category_result_log", return_value={})
        self.events = []
        self.create = self.mock("create_review_record", side_effect=lambda *args: self.events.append("record") or "CURRENT-RECORD")
        self.mock('update_formal_success', return_value={})
        self.mock('save_source_sync_task')
        self.source_write = self.mock('synchronize_source_result', side_effect=lambda *args: self.events.append('source') or {})
        self.notify = self.mock("notify_formal_review_result", side_effect=lambda *args: self.events.append("notify") or "")
        return payload, parsed

    def test_source_write_precedes_immediate_dispatch_of_only_current_record(self):
        payload, parsed = self.prepare_persistence()
        def dispatched(action_payload, record_id, **kwargs):
            self.events.append("dispatch")
            self.assertEqual(record_id, "CURRENT-RECORD")
            self.assertEqual(action_payload.get("mode"), "formal")
            self.assertEqual(kwargs["immediate_task"], payload["_flowCompensationTask"])
            return {"recordId": record_id, "outcome": "succeeded", "message": "verified"}
        compensation = self.mock("compensate_flow_record_by_id", side_effect=dispatched)
        scan = self.mock("find_due_flow_compensation_record_ids", side_effect=AssertionError("Immediate path must not scan unrelated records"))
        result = core.persist_success(payload, parsed, 1, 0)
        self.assertEqual(self.events, ["record", "source", "dispatch", "notify"])
        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["recordId"], "CURRENT-RECORD")
        compensation.assert_called_once()
        scan.assert_not_called()

    def test_prepare_preserves_zero_as_a_valid_submit_sequence_boundary(self):
        payload, parsed = self.prepare_persistence()
        first_round_todo = self.fixture()[4]
        first_round_todo.update(taskBoundaryMode="ordered_submit_before_current_todo",
                                taskSubmitSequenceIndex=0, taskTodoSequenceIndex=1)
        self.mock("resolve_current_todo_context", return_value=first_round_todo)
        core.prepare_flow_compensation_task(payload, parsed, "return_to_drafter", "saved remark", 1)
        stored_task = payload["_flowCompensationTask"]
        self.assertEqual(core.to_int(stored_task["taskSubmitSequenceIndex"]), 0)
        action_payload = {}
        core.apply_current_todo_context(action_payload, stored_task)
        self.assertTrue(core.has_ordered_submit_before_current_todo_boundary(action_payload))

    def test_dispatch_exception_retains_successful_review_and_pending_outbox(self):
        payload, parsed = self.prepare_persistence()
        self.mock("compensate_flow_record_by_id", side_effect=RuntimeError("simulated transient service fault"))
        result = core.persist_success(payload, parsed, 1, 0)
        self.assertTrue(result["success"])
        self.assertEqual(result["recordId"], "CURRENT-RECORD")
        self.assertEqual(result["status"], "flow_pending")
        self.assertEqual(result["flowActionStatus"], "pending")
        self.create.assert_called_once()
        self.source_write.assert_called_once()
        self.assertEqual(parsed["redCount"], 0)

    def test_unexpected_helper_error_cannot_invalidate_the_persisted_review(self):
        payload, parsed = self.prepare_persistence()
        self.mock("safe_attempt_immediate_flow_compensation", side_effect=RuntimeError("unexpected helper failure"))
        result = core.persist_success(payload, parsed, 1, 0)
        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "flow_pending")
        self.assertEqual(result["recordId"], "CURRENT-RECORD")
        self.create.assert_called_once()
        self.source_write.assert_called_once()

    def test_synchronous_entry_defers_only_a_copy_of_the_current_saved_task(self):
        payload, parsed = self.prepare_persistence()
        launch = self.mock("start_detached_thread", side_effect=lambda *args: self.events.append("continuation"))
        immediate = self.mock("safe_attempt_immediate_flow_compensation")
        result = core.persist_success(payload, parsed, 1, 0, defer_immediate_flow=True)
        self.assertEqual(self.events, ["record", "source", "continuation", "notify"])
        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "flow_pending")
        immediate.assert_not_called()
        launch.assert_called_once()
        target, saved_payload, record_id, saved_task = launch.call_args.args
        self.assertIs(target, immediate)
        self.assertEqual(record_id, "CURRENT-RECORD")
        self.assertIsNot(saved_payload, payload)
        self.assertEqual(saved_task, payload["_flowCompensationTask"])
        payload["_flowCompensationTask"]["taskId"] = "NEXT-ROUND"
        self.assertNotEqual(saved_task["taskId"], "NEXT-ROUND")

    def test_failure_to_start_continuation_leaves_durable_pending_result(self):
        payload, parsed = self.prepare_persistence()
        self.mock("start_detached_thread", side_effect=RuntimeError("thread startup denied"))
        immediate = self.mock("safe_attempt_immediate_flow_compensation")
        result = core.persist_success(payload, parsed, 1, 0, defer_immediate_flow=True)
        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "flow_pending")
        self.assertEqual(result["flowActionStatus"], "pending")
        immediate.assert_not_called()

    def test_skipped_dispatch_is_not_reported_as_flow_completion(self):
        payload, parsed = self.prepare_persistence()
        self.mock("compensate_flow_record_by_id", return_value={"recordId": "CURRENT-RECORD", "outcome": "skipped", "message": "lease held"})
        result = core.persist_success(payload, parsed, 1, 0)
        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "flow_pending")
        self.assertEqual(result["flowActionStatus"], "pending")

    def test_trial_never_enqueues_or_dispatches_flow(self):
        payload, parsed = self.prepare_persistence(mode="trial")
        prepare = self.mock("prepare_flow_compensation_task")
        compensation = self.mock("compensate_flow_record_by_id")
        result = core.persist_success(payload, parsed, 1, 0)
        self.assertTrue(result["success"])
        self.assertEqual(result["flowActionStatus"], "not_attempted")
        prepare.assert_not_called()
        compensation.assert_not_called()
        self.source_write.assert_not_called()
        self.notify.assert_not_called()

    def test_source_write_failure_never_dispatches(self):
        payload, parsed = self.prepare_persistence()
        self.source_write.side_effect = RuntimeError("source write failed")
        compensation = self.mock("compensate_flow_record_by_id")
        result = core.persist_success(payload, parsed, 1, 0)
        self.assertEqual(result['status'], 'source_sync_pending')
        self.assertEqual(result['recordId'], 'CURRENT-RECORD')
        self.create.assert_called_once()
        compensation.assert_not_called()

    def test_saved_red_yellow_and_third_red_routes_remain_intact(self):
        cases = [(1, 0, 1, 0, "return_to_drafter", "请根据审查意见修改"),
                 (0, 1, 1, 0, "pass_to_review", core.YELLOW_WARNING_REVIEW_REMARK),
                 (1, 0, 3, 2, "pass_to_review", core.THIRD_REVIEW_RED_AUTO_PASS_REMARK)]
        for red, yellow, reviews, returns, route, remark in cases:
            with self.subTest(red=red, yellow=yellow, reviews=reviews):
                payload, parsed = self.prepare_persistence(red=red, yellow=yellow)
                captured = []
                def dispatched(action_payload, record_id, **kwargs):
                    captured.append(copy.deepcopy(kwargs["immediate_task"]))
                    return {"recordId": record_id, "outcome": "succeeded"}
                self.mock("compensate_flow_record_by_id", side_effect=dispatched)
                result = core.persist_success(payload, parsed, reviews, returns)
                self.assertEqual(result["routeDecision"], route)
                self.assertEqual(captured[0]["routeDecision"], route)
                self.assertIn(remark, captured[0]["approvalRemark"])
                self.assertEqual(captured[0]["redCount"], red)
                self.assertEqual(captured[0]["yellowCount"], yellow)


class OutboxClaimTests(OfflineCase):
    def store(self):
        f = self.fixture()
        self.record_id = f[1]
        self.now = 1900000000000
        self.task = dict(f[3], immediateDispatchToken="SERVER-TOKEN", createdAt=self.now)
        fields = core.REVIEW_RECORD_FIELDS
        self.data = copy.deepcopy(f[2])
        self.data.update({fields["flowActionStatus"]: core.FLOW_COMPENSATION_STATUS_PENDING,
                          fields["flowActionStatus"] + "_id": core.FLOW_COMPENSATION_STATUS_PENDING,
                          fields["flowActionPayload"]: json.dumps(self.task),
                          fields["flowRetryCount"]: 0,
                          fields["flowNextRetryAt"]: self.now + 60000,
                          fields["flowLeaseUntil"]: 0})
        self.mock("current_time_ms", return_value=self.now)
        self.read = self.mock("read_flow_compensation_record", side_effect=lambda *args: {
            "recordId": self.record_id, "recordWriteUserId": "RECORD-OWNER", "formData": copy.deepcopy(self.data)})
        def update(payload, record_id, values):
            self.assertEqual(record_id, self.record_id)
            self.data.update({fields[k]: v for k, v in values.items()})
            if "flowActionStatus" in values:
                self.data[fields["flowActionStatus"] + "_id"] = values["flowActionStatus"]
        self.update = self.mock("update_flow_compensation_record", side_effect=update)
        self.execute = self.mock("execute_claimed_flow_compensation", return_value={"recordId": self.record_id, "outcome": "succeeded"})
        return f

    def test_only_server_matching_immediate_token_bypasses_sixty_second_due(self):
        self.store()
        for kwargs in ({}, {"immediate_task": dict(self.task, immediateDispatchToken="FORGED")}):
            with self.subTest(kwargs=kwargs):
                result = core.compensate_flow_record_by_id({}, self.record_id, **kwargs)
                self.assertNotEqual(result["outcome"], "succeeded")
                self.execute.assert_not_called()
        result = core.compensate_flow_record_by_id({}, self.record_id, immediate_task=self.task)
        self.assertEqual(result["outcome"], "succeeded", result)
        self.execute.assert_called_once()

    def test_valid_immediate_token_does_not_bypass_an_existing_lease(self):
        self.store()
        self.data[core.REVIEW_RECORD_FIELDS["flowLeaseUntil"]] = self.now + 30000
        result = core.compensate_flow_record_by_id({}, self.record_id, immediate_task=self.task)
        self.assertEqual(result["outcome"], "skipped")
        self.assertIn("lease", result["message"])
        self.update.assert_not_called()
        self.execute.assert_not_called()

    def test_concurrent_lease_takeover_before_claim_readback_stops_execution(self):
        self.store()
        original_update = self.update.side_effect
        def lose_lease(payload, record_id, values):
            original_update(payload, record_id, values)
            task = json.loads(self.data[core.REVIEW_RECORD_FIELDS["flowActionPayload"]])
            task["leaseToken"] = "OTHER-WORKER"
            self.data[core.REVIEW_RECORD_FIELDS["flowActionPayload"]] = json.dumps(task)
        self.update.side_effect = lose_lease
        result = core.compensate_flow_record_by_id({}, self.record_id, immediate_task=self.task)
        self.assertEqual(result["outcome"], "skipped")
        self.assertIn("lease", result["message"])
        self.execute.assert_not_called()

    def test_lease_acquired_during_todo_discovery_cannot_be_overwritten(self):
        f = self.store()
        fields = core.REVIEW_RECORD_FIELDS
        for key in ("taskId", "currentActivityId", "userId", "operatorUserId", "taskUserId", "taskName"):
            self.task.pop(key, None)
        self.task["taskSnapshotMode"] = "discover_current_digital_ai_todo"
        self.data[fields["flowActionPayload"]] = json.dumps(self.task)
        def discover(*args):
            self.data[fields["flowActionPayload"]] = json.dumps(dict(self.task, leaseToken="NEW-OWNER"))
            self.data[fields["flowLeaseUntil"]] = self.now + 120000
            return f[4]
        discovery = self.mock("resolve_current_todo_context", side_effect=discover)
        result = core.compensate_flow_record_by_id({}, self.record_id, immediate_task=self.task)
        self.assertEqual(result["outcome"], "skipped", result)
        discovery.assert_called_once()
        self.update.assert_not_called()
        self.execute.assert_not_called()
        self.assertEqual(json.loads(self.data[fields["flowActionPayload"]])["leaseToken"], "NEW-OWNER")

    def test_public_payload_cannot_force_a_future_record_due(self):
        self.store()
        result = core.compensate_flow_record_by_id({"force": True, "immediate_task": self.task,
            "_flowCompensationTask": self.task, "immediateDispatchToken": "SERVER-TOKEN"}, self.record_id)
        self.assertEqual(result["outcome"], "skipped")
        self.update.assert_not_called()
        self.execute.assert_not_called()

    def test_expired_immediate_token_cannot_compete_with_scheduled_worker(self):
        self.store()
        self.task["createdAt"] = self.now - 60001
        self.data[core.REVIEW_RECORD_FIELDS["flowActionPayload"]] = json.dumps(self.task)
        self.data[core.REVIEW_RECORD_FIELDS["flowNextRetryAt"]] = self.now - 1
        result = core.compensate_flow_record_by_id({}, self.record_id, immediate_task=self.task)
        self.assertEqual(result["outcome"], "skipped", result)
        self.update.assert_not_called()
        self.execute.assert_not_called()
        scheduled = core.compensate_flow_record_by_id({}, self.record_id)
        self.assertEqual(scheduled["outcome"], "succeeded", scheduled)
        self.execute.assert_called_once()

    def test_completed_immediate_attempt_is_not_repeated_by_the_scheduled_worker(self):
        real_execute = core.execute_claimed_flow_compensation
        f = self.store()
        self.execute.side_effect = real_execute
        self.mock("fetch_dingtalk_yida_form_instance_by_id", return_value=f[0])
        self.mock("resolve_current_todo_context", return_value=f[4])
        action = self.mock("safe_complete_flow_task", return_value="")
        self.mock("find_completed_flow_operation_id", side_effect=lambda *args: "OP-VERIFIED" if action.called else "")
        first = core.compensate_flow_record_by_id({}, self.record_id, immediate_task=self.task)
        self.assertEqual(first["outcome"], "succeeded", first)
        second = core.compensate_flow_record_by_id({}, self.record_id)
        self.assertEqual(second["outcome"], "skipped", second)
        action.assert_called_once()
        self.assertEqual(self.data[core.REVIEW_RECORD_FIELDS["flowVerifiedOperationId"]], "OP-VERIFIED")


class WorkerSafetyTests(OfflineCase):
    def execute(self, f, completed=False, lease_warning=""):
        source, record_id, data, task, todo = f
        task["leaseToken"] = "OWN-LEASE"
        self.mock("fetch_dingtalk_yida_form_instance_by_id", return_value=source)
        self.mock("resolve_current_todo_context", return_value=todo)
        self.mock("find_completed_flow_operation_id", side_effect=["OP-ALREADY"] if completed else ["", "OP-VERIFIED"])
        self.mock("update_flow_compensation_record")
        self.mock("verify_flow_compensation_lease", return_value=lease_warning)
        action = self.mock("safe_complete_flow_task", return_value="")
        result = core.execute_claimed_flow_compensation({}, record_id, data, task)
        return result, action

    def test_lease_lost_after_source_verification_never_calls_flow_action(self):
        result, action = self.execute(self.fixture(), lease_warning="lease lost")
        self.assertNotEqual(result["outcome"], "succeeded")
        action.assert_not_called()

    def test_stale_claim_cannot_restore_its_token_over_the_new_lease_owner(self):
        f = self.fixture()
        fields = core.REVIEW_RECORD_FIELDS
        now = 1900000000000
        stale_task = dict(f[3], leaseToken="STALE-A")
        stored = dict(f[2], **{fields["flowActionStatus"]: core.FLOW_COMPENSATION_STATUS_PENDING,
            fields["flowActionStatus"] + "_id": core.FLOW_COMPENSATION_STATUS_PENDING,
            fields["flowActionPayload"]: json.dumps(dict(f[3], leaseToken="OWNER-B")),
            fields["flowLeaseUntil"]: now + 60000})
        self.mock("current_time_ms", return_value=now)
        self.mock("read_flow_compensation_record", side_effect=lambda *args: {
            "recordId": f[1], "formData": copy.deepcopy(stored)})
        self.mock("fetch_dingtalk_yida_form_instance_by_id", return_value=f[0])
        self.mock("resolve_current_todo_context", return_value=f[4])
        self.mock("find_completed_flow_operation_id", side_effect=["", "OP-VERIFIED"])
        def update(payload, record_id, values):
            stored.update({fields[k]: v for k, v in values.items()})
        updates = self.mock("update_flow_compensation_record", side_effect=update)
        action = self.mock("safe_complete_flow_task", return_value="")
        result = core.execute_claimed_flow_compensation({}, f[1], f[2], stale_task)
        self.assertNotEqual(result["outcome"], "succeeded", result)
        action.assert_not_called()
        self.assertEqual(json.loads(stored[fields["flowActionPayload"]])["leaseToken"], "OWNER-B")
        self.assertFalse(any("flowActionPayload" in call.args[2] and
            json.loads(call.args[2]["flowActionPayload"]).get("leaseToken") == "STALE-A"
            for call in updates.call_args_list), "Stale worker must never restore its old lease token")

    def test_existing_exact_completion_evidence_prevents_duplicate_agree(self):
        result, action = self.execute(self.fixture(), completed=True)
        self.assertEqual(result["outcome"], "succeeded", result)
        action.assert_not_called()

    def test_not_yet_visible_todo_remains_retryable_without_any_action(self):
        f = self.fixture()
        f[4].clear()
        result, action = self.execute(f)
        self.assertEqual(result["outcome"], "retry", result)
        action.assert_not_called()

    def test_discovered_task_is_pinned_to_exact_completion_evidence(self):
        f = self.fixture()
        task = f[3]
        for key in ("taskId", "currentActivityId", "userId", "taskUserId", "operatorUserId", "taskName"):
            task.pop(key, None)
        task.update(taskSnapshotMode="discover_current_digital_ai_todo", leaseToken="OWN-LEASE")
        self.mock("fetch_dingtalk_yida_form_instance_by_id", return_value=f[0])
        self.mock("resolve_current_todo_context", return_value=f[4])
        evidence = self.mock("find_completed_flow_operation_id", side_effect=["", "OP-EXACT"])
        self.mock("update_flow_compensation_record")
        self.mock("verify_flow_compensation_lease", return_value="")
        action = self.mock("safe_complete_flow_task", return_value="")
        result = core.execute_claimed_flow_compensation({}, f[1], f[2], task)
        self.assertEqual(result["outcome"], "succeeded", result)
        action.assert_called_once()
        self.assertEqual(evidence.call_args.args[1:3], (f[4]["taskId"], f[4]["currentActivityId"]))
        self.assertEqual(action.call_args.args[0]["_flowPinnedIdentity"]["taskId"], f[4]["taskId"])

    def test_changed_source_result_or_review_round_never_acts(self):
        for mutation in ("bodyRichText", "recordId", "reviewCount", "taskId"):
            with self.subTest(mutation=mutation):
                f = self.fixture()
                if mutation == "bodyRichText":
                    f[0]["data"][core.get_source_field_config(f[3])[mutation]] = "新的正文"
                elif mutation == "taskId":
                    f[4][mutation] = "NEXT-ROUND-TASK"
                else:
                    f[0]["data"][core.get_form_config(f[3])[mutation]] = 999 if mutation == "reviewCount" else "OTHER-RECORD"
                result, action = self.execute(f)
                self.assertNotEqual(result["outcome"], "succeeded", result)
                action.assert_not_called()

    def test_real_lease_guard_rejects_changed_token_expiry_and_status(self):
        f = self.fixture()
        now = 1900000000000
        fields = core.REVIEW_RECORD_FIELDS
        self.mock("current_time_ms", return_value=now)
        for status, token, expiry, accepted in (
            (core.FLOW_COMPENSATION_STATUS_PENDING, "OWN", now + 50000, True),
            (core.FLOW_COMPENSATION_STATUS_PENDING, "OTHER", now + 50000, False),
            (core.FLOW_COMPENSATION_STATUS_PENDING, "OWN", now - 1, False),
            (core.FLOW_COMPENSATION_STATUS_SUCCEEDED, "OWN", now + 50000, False),
        ):
            with self.subTest(status=status, token=token, expiry=expiry):
                data = dict(f[2], **{fields["flowActionStatus"]: status,
                    fields["flowActionStatus"] + "_id": status,
                    fields["flowActionPayload"]: json.dumps(dict(f[3], leaseToken=token)),
                    fields["flowLeaseUntil"]: expiry})
                self.mock("read_flow_compensation_record", return_value={"recordId": f[1], "formData": data})
                warning = core.verify_flow_compensation_lease({}, f[1], "OWN")
                self.assertEqual(not bool(warning), accepted)


class ResultRefreshIsolationTests(OfflineCase):
    def test_result_refresh_succeeds_without_outbox_or_flow_actions(self):
        identity = patch.object(core.source_recovery, 'verify')
        identity.start(); self.addCleanup(identity.stop)
        f = self.fixture()
        request = {"requestId": "OFFLINE-REFRESH", "sourceFormUuid": f[3]["sourceFormUuid"],
                   "sourceFormInstId": "DISTINCT-SOURCE", "processInstanceId": "PROCESS",
                   "expectedRecordId": "OLD-RECORD", "expectedSourceSnapshotSha256": "HASH"}
        parsed = {"parseSuccess": True, "reviewConclusion": "审查通过", "redCount": 0,
                  "yellowCount": 0, "blueCount": 0, "details": []}
        for name in ("require_formal_runtime_ready", "assert_live_review_source_unchanged",
                     "apply_deterministic_reviews", "apply_final_source_boundary",
                     "ensure_document_summary", "apply_generated_document_summary"):
            self.mock(name)
        self.mock("hydrate_formal_payload", side_effect=lambda p: p.update(_reviewSourceHash="HASH",_sourceFormData=source['data']))
        fields = core.get_form_config(dict(f[3], mode="formal"))
        source = copy.deepcopy(f[0])
        source["data"][fields["recordId"]] = "OLD-RECORD"
        self.mock("fetch_source_instance", return_value=source)
        self.mock("current_formal_review_count", return_value=1)
        self.mock('find_same_submission_record',return_value=None)
        self.mock("run_ai_review_pipeline", return_value=parsed)
        self.mock("create_review_record", return_value="REFRESHED-RECORD")
        self.mock("safe_reconcile_review_detail_resolution", return_value="")
        self.mock('update_formal_success',return_value={})
        self.mock('save_source_sync_task')
        source_write = self.mock('synchronize_source_result')
        forbidden = {name: self.mock(name, side_effect=AssertionError("Refresh cannot call " + name))
                     for name in ("prepare_flow_compensation_task", "compensate_flow_record_by_id",
                                  "safe_attempt_immediate_flow_compensation", "complete_flow_task",
                                  "return_flow_task", "notify_formal_review_result")}
        result = core.refresh_result_only(request)
        self.assertTrue(result["success"])
        self.assertEqual(result["flowActionStatus"], "not_attempted")
        self.assertEqual(result["recordId"], "REFRESHED-RECORD")
        source_write.assert_called_once()
        for mock in forbidden.values():
            mock.assert_not_called()


class RestartEffectEvidenceTests(OfflineCase):
    def setUp(self):
        super().setUp()
        self.stack.enter_context(patch.object(core.time, "sleep"))
        self.stack.enter_context(patch.dict(os.environ, {"YIDA_RESTART_VERIFY_ENABLED": "true"}))

    def records(self):
        # The observed test-red-review-verification.json projection uses a
        # Chinese display action and the machine actionExit=restart. IDs and
        # names here are synthetic; taskId=null is intentional production shape.
        return [
            {"type": "HISTORY", "action": "提交申请", "actionExit": "submit",
             "processInstanceId": "PROCESS", "activityId": "DRAFTER", "taskId": "null"},
            {"type": "HISTORY", "action": "重定向流程实例", "actionExit": "restart",
             "operateType": "REDIRECT_PROCESS", "operatorUserId": "883276204",
             "processInstanceId": "PROCESS", "activityId": "AI-NODE", "taskId": "null"},
            {"type": "TODO", "actionExit": "doing", "operatorUserId": "DRAFTER",
             "processInstanceId": "PROCESS", "activityId": "DRAFTER", "taskId": "DRAFTER-TASK"},
        ]

    def verify(self, records):
        self.mock("fetch_dingtalk_yida_operation_records", return_value=records)
        return core.verify_restart_instance_effect({}, "AI-TASK", "PROCESS", "AI-NODE",
                                                   "883276204", "offline", "offline")

    def test_current_machine_restart_action_is_verified_despite_chinese_display_action(self):
        self.assertEqual(self.verify(self.records()), "changed")

    def test_old_restart_before_latest_resubmit_does_not_complete_current_round(self):
        records = self.records()
        records.insert(2, dict(records[0]))
        self.assertNotEqual(self.verify(records), "changed")

    def test_non_digital_restart_with_return_word_is_not_accepted(self):
        records = self.records()
        records[1].update(operatorUserId="HUMAN", remark="请退回修改")
        self.assertNotEqual(self.verify(records), "changed")

    def test_wrong_task_or_activity_cannot_supply_return_evidence(self):
        for change in ({"taskId": "OTHER-AI-TASK"}, {"activityId": "OTHER-NODE"}):
            with self.subTest(change=change):
                records = self.records()
                records[1].update(change)
                self.assertNotEqual(self.verify(records), "changed")

    def test_same_ai_todo_still_present_prevents_return_confirmation(self):
        records = self.records()
        records[-1].update(taskId="AI-TASK", activityId="AI-NODE", operatorUserId="883276204")
        self.assertNotEqual(self.verify(records), "changed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
