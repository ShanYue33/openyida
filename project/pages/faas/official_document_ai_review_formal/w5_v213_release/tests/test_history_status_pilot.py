import copy
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
os.environ.update(YIDA_ENV_PROFILE="formal", YIDA_RUNTIME_CONFIG_PATH=str(BASE / "formal-runtime-config.json"), YIDA_WRITE_ENABLED="false")
import review_core as core


def finding(rule, location, quote):
    return {
        "issueTitle": "主体名称需核查", "riskLevel": "红色风险", "rule": rule,
        "location": location, "originalSnippet": quote,
        "description": "名称错误。", "suggestion": "核查原文。", "handleType": "人工确认",
    }


class HistoryStatusPilotTests(unittest.TestCase):
    def setUp(self):
        self.fields = core.REVIEW_RECORD_FIELDS
        self.form = core.HISTORY_STATUS_PILOT_FORM_UUID

    def rows(self, *details):
        return core.build_record_detail_rows(list(details), self.fields)

    def prior(self, rows, instance="OLD"):
        return ({"formInstId": instance}, {self.fields["detailTable"]: rows}, instance)

    def test_false_positive_disappears_without_false_resolved_claim(self):
        old = self.rows(finding("K4 标点与文字表述规范", "公文标题", "关于变更投资主体的请示"))
        original = copy.deepcopy(old)
        with patch.object(core, "update_review_record_detail_subtable") as write:
            changed = core.reconcile_pilot_history_status(
                {"sourceFormUuid": self.form}, "CURRENT", [], [self.prior(old)])
        self.assertEqual(changed, (1, 1))
        latest = write.call_args.args[2]
        self.assertEqual(latest[0][self.fields["detailResolved"]], "本轮未再检出")
        self.assertEqual(old, original)  # A prior review remains an unchanged record.

    def test_same_rule_different_occurrence_is_not_carried_as_current(self):
        old = self.rows(finding("B1 公司、部门称谓规范", "正文第2段", "成都长虹网络科技有限责任公司"))
        current = self.rows(finding("B1 公司、部门称谓规范", "正文第3段", "四川长虹新网科技有限责任公司"))
        with patch.object(core, "update_review_record_detail_subtable") as write:
            core.reconcile_pilot_history_status(
                {"sourceFormUuid": self.form}, "CURRENT", current, [self.prior(old)])
        statuses = [r[self.fields["detailResolved"]] for r in write.call_args.args[2]]
        self.assertEqual(statuses, ["本轮检出", "本轮未再检出"])

    def test_same_occurrence_remains_detected_and_history_is_separate(self):
        issue = finding("F2 要素完整性", "正文第4段", "批准：张三")
        old, current = self.rows(issue), self.rows(issue)
        with patch.object(core, "update_review_record_detail_subtable") as write:
            core.reconcile_pilot_history_status(
                {"sourceFormUuid": self.form}, "CURRENT", current, [self.prior(old)])
        records = write.call_args.args[2]
        self.assertEqual([r[self.fields["detailResolved"]] for r in records],
                         ["本轮检出", "本轮仍检出"])
        source_fields = core.FORM_FIELD_MAPS[self.form]
        projected = core.build_source_detail_rows_from_review_record_rows(
            records, source_fields, preserve_status=True)
        history = core.build_pilot_history_rows(projected, source_fields)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0][source_fields["historyDetailResolved"]], "本轮仍检出")

    def test_changed_model_explanation_keeps_same_source_occurrence(self):
        old_issue = finding("B1 公司、部门称谓规范", "正文第2段", "成都长虹网络科技有限责任公司")
        new_issue = dict(old_issue, issueTitle="主体名称不规范", description="请复核公司主体。",
                         suggestion="以工商登记名称为准。")
        old = self.rows(old_issue)
        current = self.rows(new_issue)
        with patch.object(core, "update_review_record_detail_subtable") as write:
            core.reconcile_pilot_history_status(
                {"sourceFormUuid": self.form}, "CURRENT", current, [self.prior(old)])
        self.assertEqual([row[self.fields["detailResolved"]] for row in write.call_args.args[2]],
                         ["本轮检出", "本轮仍检出"])

    def test_reworded_prior_rounds_do_not_duplicate_history(self):
        first = finding("B1 公司、部门称谓规范", "正文第2段", "成都长虹网络科技有限责任公司")
        second = dict(first, issueTitle="公司全称需核对", description="换一种说明。")
        with patch.object(core, "update_review_record_detail_subtable") as write:
            core.reconcile_pilot_history_status(
                {"sourceFormUuid": self.form}, "CURRENT", [],
                [self.prior(self.rows(second), "ROUND2"), self.prior(self.rows(first), "ROUND1")])
        latest = write.call_args.args[2]
        self.assertEqual(len(latest), 1)
        self.assertEqual(latest[0][self.fields["detailResolved"]], "本轮未再检出")

    def test_repeated_quotation_does_not_merge_distinct_positions(self):
        issue = finding("K4 标点与文字表述规范", "正文第2段", "本事项请审批。")
        second = dict(issue, location="正文第5段")
        current = self.rows(issue)
        with patch.object(core, "update_review_record_detail_subtable") as write:
            core.reconcile_pilot_history_status(
                {"sourceFormUuid": self.form}, "CURRENT", current,
                [self.prior(self.rows(issue, second))])
        self.assertEqual([row[self.fields["detailResolved"]] for row in write.call_args.args[2]],
                         ["本轮检出", "本轮仍检出", "本轮未再检出"])

    def test_legacy_resolved_value_needs_new_evidence(self):
        old = self.rows(finding("W5 错别字与文字准确性", "公文标题", "某项目的请示"))
        old[0][self.fields["detailResolved"]] = "是"
        with patch.object(core, "update_review_record_detail_subtable") as write:
            core.reconcile_pilot_history_status(
                {"sourceFormUuid": self.form}, "CURRENT", [], [self.prior(old)])
        self.assertEqual(write.call_args.args[2][0][self.fields["detailResolved"]], "本轮未再检出")

    def test_history_table_uses_subtable_api_and_preserves_current_table(self):
        fields = core.FORM_FIELD_MAPS[self.form]
        payload = {"sourceFormUuid": self.form, "sourceFormInstId": "SOURCE"}
        data = {fields["status"]: "审查完成", fields["detailTable"]: [{fields["detailIssueTitle"]: "本轮"}],
                fields["historyDetailTable"]: [{fields["historyDetailIssueTitle"]: "历史"}]}
        with patch.object(core, "dingtalk_yida_write_openapi_context", return_value=("app", "user", "token", "access")), \
             patch.object(core, "resolve_source_form_instance_id_for_writeback", return_value="SOURCE"), \
             patch.object(core, "dingtalk_yida_openapi_request", return_value={"success": True}) as request:
            core.dingtalk_yida_update_form_instance_data(payload, data, "updateSourceRecord")
        self.assertEqual(request.call_count, 3)
        self.assertEqual(request.call_args_list[0].args[1], "PUT")
        table_calls = request.call_args_list[1:]
        self.assertEqual([call.args[3]["tableFieldIds"] for call in table_calls],
                         [fields["detailTable"], fields["historyDetailTable"]])
        self.assertEqual(json.loads(table_calls[1].args[3]["updateFormDataJson"])[fields["historyDetailTable"]][0]
                         [fields["historyDetailIssueTitle"]], "历史")

    def test_empty_current_notice_is_not_a_risk_finding(self):
        fields = core.FORM_FIELD_MAPS[self.form]
        row = core.pilot_no_current_notice_row(fields)
        self.assertEqual(row[fields["detailIssueTitle"]], "本轮未检出审查问题（系统提示）")
        self.assertEqual(row[fields["detailRiskLevel"]], "")
        self.assertEqual(row[fields["detailResolved"]], "")
        self.assertEqual(row[fields["detailRule"]], "")

    def test_second_round_without_findings_replaces_stale_source_rows(self):
        fields = core.FORM_FIELD_MAPS[self.form]
        payload = {"sourceFormUuid": self.form,
                   "_sourceAiDetailRows": [{fields["detailIssueTitle"]: "旧问题"}],
                   "_historyStatusProjectionSucceeded": True}
        parsed = {"details": [], "reviewConclusion": "通过", "riskSummary": "本轮未检出风险问题。",
                  "redCount": 0, "yellowCount": 0, "blueCount": 0}
        with patch.object(core, "source_history_detail_rows_for_writeback", return_value=[]) as projection, \
             patch.object(core, "update_source_record") as write, \
             patch.object(core, "log_background"):
            core.update_formal_success(payload, parsed, "RECORD", 1, 2, 1, {})
        self.assertTrue(projection.called)
        form_data = write.call_args.args[1]
        self.assertEqual(len(form_data[fields["detailTable"]]), 1)
        self.assertEqual(form_data[fields["detailTable"]][0][fields["detailIssueTitle"]],
                         "本轮未检出审查问题（系统提示）")
        self.assertEqual(form_data[fields["historyDetailTable"]], [])
        self.assertEqual(form_data[fields["redCount"]], 0)


if __name__ == "__main__":
    unittest.main()
