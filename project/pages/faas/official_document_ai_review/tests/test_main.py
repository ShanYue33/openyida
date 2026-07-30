import importlib.util
import io
import json
import os
import sys
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path


class FakeRequestsModule:
    def Session(self):
        return types.SimpleNamespace(post=lambda *args, **kwargs: None)


def load_module():
    sys.modules.setdefault("requests", FakeRequestsModule())
    module_path = Path(__file__).resolve().parents[1] / "main.py"
    spec = importlib.util.spec_from_file_location("official_document_ai_review_main", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeResponse:
    def __init__(self, status_code, payload, text=""):
        self.status_code = status_code
        self.payload = payload
        self.text = text
        self.headers = {}

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def post(self, *args, **kwargs):
        self.calls += 1
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def get(self, *args, **kwargs):
        self.calls += 1
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def put(self, *args, **kwargs):
        self.calls += 1
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeContext:
    def __init__(self, body):
        self.req = types.SimpleNamespace(body=body)
        self.res = types.SimpleNamespace(json=lambda payload: payload)
        self.logs = []
        self.errors = []

    def log(self, message):
        self.logs.append(message)

    def error(self, message):
        self.errors.append(message)


def restore_env(name, value):
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value


class OfficialDocumentAiReviewTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()
        if hasattr(self.mod, "DINGTALK_ACCESS_TOKEN_CACHE"):
            self.mod.DINGTALK_ACCESS_TOKEN_CACHE.clear()

    def install_restart_context_mocks(
        self,
        process_id="PROC-RETURN-001",
        task_id="88598546039",
        current_activity_id="node_ai_review",
        user_id="approver001",
        source_form_uuid=None,
        source_form_inst_id="FINST-RETURN-001",
        target_activity_id="sid-restartevent",
    ):
        source_form_uuid = source_form_uuid or self.mod.REQUEST_FORM_UUID

        def fake_fetch_process_instance(payload, process_instance_id):
            self.assertEqual(process_instance_id, process_id)
            return {
                "processInstanceId": process_id,
                "formUuid": source_form_uuid,
                "formInstId": source_form_inst_id,
            }

        def fake_operation_records(payload, process_instance_id, query_user_id, system_token, access_token):
            self.assertEqual(process_instance_id, process_id)
            return {
                "result": [
                    {
                        "type": "NEW_PROCESS",
                        "action": "SUBMIT",
                        "processInstanceId": process_id,
                        "activityId": target_activity_id,
                        "operatorUserId": "drafter001",
                    },
                    {
                        "type": "TODO",
                        "taskType": "TODO",
                        "processInstanceId": process_id,
                        "taskId": task_id,
                        "activityId": current_activity_id,
                        "domainList": [{"operatorAgentIdList": [{"userId": user_id}]}],
                        "operatorUserId": user_id,
                    },
                ]
            }

        self.mod.fetch_dingtalk_yida_process_instance = fake_fetch_process_instance
        self.mod.fetch_dingtalk_yida_operation_records = fake_operation_records

    def test_plain_execution_body_uuid_is_source_form_instance_id(self):
        form_instance_id = "dcd5b750-7685-4f35-bb90-1393d2755373"
        result = self.mod.parse_plain_execution_body(form_instance_id)
        self.assertEqual(result["mode"], "formal")
        self.assertEqual(result["sourceFormInstId"], form_instance_id)
        self.assertNotIn("processInstanceId", result)

    def test_parse_request_payload_treats_top_level_uuid_as_source_form_instance_id(self):
        form_instance_id = "dcd5b750-7685-4f35-bb90-1393d2755373"
        result = self.mod.parse_request_payload(FakeContext(form_instance_id))
        self.assertEqual(result["mode"], "formal")
        self.assertEqual(result["sourceFormInstId"], form_instance_id)
        self.assertNotIn("processInstanceId", result)
        self.assertEqual(result["targetActivityId"], "sid-restartevent")

    def test_received_identity_log_keeps_distinct_form_and_process_ids(self):
        payload = {
            "sourceFormInstId": "FINST-RECEIVED-001",
            "processInstanceId": "PROC-RECEIVED-001",
        }
        detail = self.mod.build_received_identity_log(payload)
        self.assertFalse(detail["receivedSourceEqualsProcess"])
        self.assertTrue(detail["hasDistinctReceivedSourceFormInstId"])
        self.assertEqual(detail["sourceFormInstId"], "FINS***-001")
        self.assertEqual(detail["processInstanceId"], "PROC***-001")

    def test_fetch_source_instance_prefers_trusted_form_instance_id_over_process_id(self):
        calls = []
        self.mod.fetch_dingtalk_yida_process_instance = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("trusted form instance id must be read before processInstanceInfo")
        )

        def fake_fetch_form(payload, form_inst_id):
            calls.append(form_inst_id)
            return {
                "success": True,
                "result": {
                    "data": {
                        "formInstId": form_inst_id,
                        "formData": {},
                    }
                },
            }

        self.mod.fetch_dingtalk_yida_form_instance_by_id = fake_fetch_form
        payload = {
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormInstId": "FINST-READ-DIRECT",
            "processInstanceId": "PROC-READ-DIRECT",
        }
        result = self.mod.fetch_source_instance(payload)
        self.assertEqual(calls, ["FINST-READ-DIRECT"])
        self.assertEqual(result["result"]["data"]["formInstId"], "FINST-READ-DIRECT")
        self.assertEqual(payload["sourceFormInstIdSource"], "payload.sourceFormInstId")

    def test_fetch_source_instance_rejects_source_form_id_equal_to_process_id(self):
        process_id = "449c1f9f-206c-4bb0-a463-63906111cd57"
        self.mod.fetch_dingtalk_yida_process_instance = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("invalid sourceFormInstId must fail before processInstanceInfo")
        )
        payload = {
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormInstId": process_id,
            "processInstanceId": process_id,
        }
        with self.assertRaises(self.mod.ReviewError) as ctx:
            self.mod.fetch_source_instance(payload)
        self.assertEqual(ctx.exception.code, "SOURCE_FORM_INST_ID_INVALID")
        self.assertIn("sourceFormInstId equals processInstanceId", str(ctx.exception))

    def test_fetch_source_instance_allows_process_connector_process_form_same_id(self):
        calls = []
        process_id = "b4a28ce1-9e4d-454c-a6cc-46745df64bd9"
        self.mod.fetch_dingtalk_yida_process_instance = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("allowed same-id process form must read by form instance id")
        )

        def fake_fetch_form(payload, form_inst_id):
            calls.append(form_inst_id)
            return {
                "success": True,
                "result": {
                    "data": {
                        "formInstId": form_inst_id,
                        "formData": {},
                    }
                },
            }

        self.mod.fetch_dingtalk_yida_form_instance_by_id = fake_fetch_form
        payload = {
            "mode": "formal",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": "FORM-GENERIC-PROCESS-FORM",
            "triggerSource": "yida_process_connector",
            "sourceFormInstId": process_id,
            "processInstanceId": process_id,
        }
        result = self.mod.fetch_source_instance(payload)
        self.assertEqual(calls, [process_id])
        self.assertEqual(result["result"]["data"]["formInstId"], process_id)
        self.assertEqual(payload["sourceFormInstIdSource"], "payload.sourceFormInstId")

    def test_write_openapi_context_prefers_write_user_id_only_for_writeback(self):
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        old_write_user_id = os.environ.get("YIDA_WRITE_USER_ID")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "env-user"
            os.environ["YIDA_WRITE_USER_ID"] = "env-write-user"
            self.mod.get_dingtalk_access_token = lambda: "access-token"
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "writeUserId": "writer001",
                "triggerUserId": "drafter001",
            }

            _, write_user_id, _, _ = self.mod.dingtalk_yida_write_openapi_context(payload)
            _, normal_user_id, _, _ = self.mod.dingtalk_yida_openapi_context(payload)

            self.assertEqual(write_user_id, "writer001")
            self.assertEqual(normal_user_id, "drafter001")
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)
            restore_env("YIDA_WRITE_USER_ID", old_write_user_id)

    def test_parse_pass_without_details(self):
        text = (
            "【审查结论】\n通过\n\n"
            "【风险摘要】\n未发现明显风险。\n\n"
            "【风险统计】\n红色风险：0项\n黄色预警：0项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
        )
        result = self.mod.parse_ai_review_text(text)
        self.assertTrue(result["parseSuccess"])
        self.assertEqual(result["reviewConclusion"], "通过")
        self.assertEqual(result["redCount"], 0)
        self.assertEqual(result["details"], [])
        self.assertEqual(result.get("documentSummary", ""), "")

    def test_parse_json_without_risks_uses_json_protocol(self):
        text = json.dumps({
            "schemaVersion": "1.0",
            "documentSummary": "申请采购测试设备以保障项目交付。",
            "reviewConclusion": "建议退回修改",
            "riskSummary": "模型声明存在风险。",
            "redCount": 9,
            "yellowCount": 8,
            "blueCount": 7,
            "details": [],
            "ignoredTopLevel": "不得写回",
        }, ensure_ascii=False)

        result = self.mod.parse_ai_review_text(text)

        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["parseProtocol"], "json-v1")
        self.assertEqual(result["reviewConclusion"], "待确认")
        self.assertEqual(result["documentSummary"], "申请采购测试设备以保障项目交付。")
        self.assertEqual(result["riskSummary"], "AI返回的风险明细格式不完整，异常内容已过滤，请人工审核。")
        self.assertEqual((result["redCount"], result["yellowCount"], result["blueCount"]), (0, 0, 0))
        self.assertEqual(result["details"], [])
        self.assertNotIn("ignoredTopLevel", result)

    def test_parse_json_filters_invalid_details_and_defaults_optional_fields(self):
        text = json.dumps({
            "schemaVersion": "1.0",
            "reviewConclusion": "通过",
            "redCount": 0,
            "yellowCount": 0,
            "blueCount": 0,
            "details": [
                {
                    "issueTitle": "金额表达缺少完整单位",
                    "riskLevel": "⛔红色风险",
                    "description": "原文金额单位表达不完整。",
                    "extraField": "不得写回",
                },
                {
                    "issueTitle": "缺少问题说明",
                    "riskLevel": "黄色预警",
                },
                "异常字符串",
                {},
            ],
        }, ensure_ascii=False)

        result = self.mod.parse_ai_review_text(text)

        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["reviewConclusion"], "建议退回修改")
        self.assertEqual((result["redCount"], result["yellowCount"], result["blueCount"]), (1, 0, 0))
        self.assertEqual(result["rawReviewDetailsCount"], 4)
        self.assertEqual(result["normalizedReviewDetailsCount"], 1)
        self.assertEqual(result["droppedReviewDetailsCount"], 3)
        self.assertEqual(len(result["details"]), 1)
        detail = result["details"][0]
        self.assertEqual(detail["rule"], "AI未返回对应规则")
        self.assertEqual(detail["location"], "正文")
        self.assertEqual(detail["originalSnippet"], "")
        self.assertEqual(detail["suggestion"], "请人工复核并完善")
        self.assertEqual(detail["handleType"], "修改后再提交")
        self.assertNotIn("extraField", detail)
        self.assertEqual(
            result["riskSummary"],
            "共发现1项风险问题，其中红色风险1项、黄色预警0项、蓝色提示0项；主要问题：金额表达缺少完整单位。",
        )

    def test_parse_json_empty_details_without_risk_signal_passes(self):
        text = json.dumps({
            "schemaVersion": "1.0",
            "reviewConclusion": "通过",
            "redCount": 0,
            "yellowCount": 0,
            "blueCount": 0,
            "details": [],
        }, ensure_ascii=False)

        result = self.mod.parse_ai_review_text(text)

        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["reviewConclusion"], "通过")
        self.assertEqual(result["details"], [])
        self.assertEqual(
            result["riskSummary"],
            "未发现符合当前企业知识规则触发条件的风险问题。",
        )

    def test_parse_json_nonpass_conclusion_without_valid_details_requires_manual_review(self):
        result = self.mod.parse_ai_review_text(json.dumps({
            "schemaVersion": "1.0",
            "reviewConclusion": "待确认",
            "redCount": 0,
            "yellowCount": 0,
            "blueCount": 0,
            "details": [],
        }, ensure_ascii=False))

        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["reviewConclusion"], "待确认")
        self.assertTrue(result["allDetailsDroppedWithRiskSignal"])
        self.assertEqual(result["riskSummary"], "AI返回的风险明细格式不完整，异常内容已过滤，请人工审核。")

    def test_parse_json_all_invalid_details_require_manual_review(self):
        result = self.mod.parse_ai_review_text(json.dumps({
            "schemaVersion": "1.0",
            "reviewConclusion": "通过",
            "redCount": 0,
            "yellowCount": 0,
            "blueCount": 0,
            "details": [
                {"issueTitle": "缺少说明", "riskLevel": "黄色预警"},
                {"issueTitle": "风险等级错误", "riskLevel": "紫色", "description": "异常"},
            ],
        }, ensure_ascii=False))

        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["reviewConclusion"], "待确认")
        self.assertEqual(result["details"], [])
        self.assertEqual(result["droppedReviewDetailsCount"], 2)
        self.assertEqual(
            result["droppedDetailReasons"],
            {"missingDescription": 1, "invalidRiskLevel": 1},
        )

    def test_parse_json_suppresses_default_ignorable_blue_and_yellow_requires_confirmation(self):
        blue_result = self.mod.parse_ai_review_text(json.dumps({
            "schemaVersion": "1.0",
            "reviewConclusion": "建议退回修改",
            "details": [{
                "issueTitle": "表达提示",
                "riskLevel": "蓝色提示",
                "description": "原文存在可优化表达。",
            }],
        }, ensure_ascii=False))
        yellow_result = self.mod.parse_ai_review_text(json.dumps({
            "schemaVersion": "1.0",
            "reviewConclusion": "通过",
            "details": [{
                "issueTitle": "依据需确认",
                "riskLevel": "黄色预警",
                "description": "原文缺少规则明确要求的依据。",
            }],
        }, ensure_ascii=False))

        self.assertEqual(blue_result["reviewConclusion"], "通过")
        self.assertEqual(blue_result["blueCount"], 0)
        self.assertEqual(blue_result["details"], [])
        self.assertFalse(blue_result["allDetailsDroppedWithRiskSignal"])
        self.assertEqual(blue_result["droppedDetailReasons"], {"ignoredHandleType": 1})
        self.assertEqual(yellow_result["reviewConclusion"], "待确认")
        self.assertEqual(yellow_result["details"][0]["handleType"], "人工确认")

    def test_parse_json_suppresses_explicitly_ignorable_yellow_detail(self):
        result = self.mod.parse_ai_review_text(json.dumps({
            "schemaVersion": "1.0",
            "reviewConclusion": "待确认",
            "yellowCount": 1,
            "details": [{
                "issueTitle": "落款部门名称无法唯一匹配",
                "riskLevel": "黄色预警",
                "rule": "B1 公司、部门称谓规范",
                "location": "正文末尾",
                "description": "标准清单中包含该部门名称，原文无需修改。",
                "suggestion": "若原文与标准名称完全一致，则删除此条。",
                "handleType": "可忽略",
            }],
        }, ensure_ascii=False))

        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["reviewConclusion"], "通过")
        self.assertEqual((result["redCount"], result["yellowCount"], result["blueCount"]), (0, 0, 0))
        self.assertEqual(result["details"], [])
        self.assertEqual(result["riskSummary"], "未发现符合当前企业知识规则触发条件的风险问题。")
        self.assertEqual(result["suppressedReviewDetailsCount"], 1)
        self.assertEqual(result["droppedDetailReasons"], {"ignoredHandleType": 1})

    def test_parse_json_suppresses_external_name_warning_without_verification_result(self):
        result = self.mod.parse_ai_review_text(json.dumps({
            "schemaVersion": "1.0",
            "reviewConclusion": "待确认",
            "yellowCount": 1,
            "details": [{
                "issueTitle": "外部单位名称需联网核验",
                "riskLevel": "黄色预警",
                "rule": "K4 外部单位名称及简称规范性核验",
                "location": "正文第2段",
                "description": "正文涉及外部供应商“深圳洪诺科技有限公司”，当前未提供联网核验结果。",
                "suggestion": "建议通过权威渠道核验工商登记名称是否准确。",
                "handleType": "人工确认",
            }],
        }, ensure_ascii=False))

        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["reviewConclusion"], "通过")
        self.assertEqual(result["yellowCount"], 0)
        self.assertEqual(result["details"], [])
        self.assertEqual(result["suppressedReviewDetailsCount"], 1)
        self.assertEqual(result["droppedDetailReasons"], {"externalVerificationUnavailable": 1})

    def test_parse_json_keeps_external_name_mismatch_with_authoritative_verification_result(self):
        result = self.mod.parse_ai_review_text(json.dumps({
            "schemaVersion": "1.0",
            "reviewConclusion": "待确认",
            "yellowCount": 1,
            "details": [{
                "issueTitle": "外部单位名称与工商登记不一致",
                "riskLevel": "黄色预警",
                "rule": "K4 外部单位名称及简称规范性核验",
                "location": "正文第2段",
                "description": "工商登记查询结果显示标准名称为“深圳市洪诺科技有限公司”，与原文不一致。",
                "suggestion": "请按已核验的工商登记名称修正。",
                "handleType": "人工确认",
            }],
        }, ensure_ascii=False))

        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["reviewConclusion"], "待确认")
        self.assertEqual(result["yellowCount"], 1)
        self.assertEqual(len(result["details"]), 1)

    def test_parse_json_missing_schema_version_is_accepted_and_diagnosed(self):
        result = self.mod.parse_ai_review_text(json.dumps({
            "documentSummary": {"unexpected": "type"},
            "reviewConclusion": "通过",
            "details": [],
        }, ensure_ascii=False))

        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["parseProtocol"], "json-v1")
        self.assertTrue(result["schemaVersionMissing"])
        self.assertEqual(result["documentSummary"], "")

    def test_parse_json_requires_object_root_and_details_array(self):
        root_result = self.mod.parse_ai_review_text("[]")
        missing_result = self.mod.parse_ai_review_text('{"schemaVersion":"1.0"}')
        type_result = self.mod.parse_ai_review_text(
            '{"schemaVersion":"1.0","details":{}}'
        )

        self.assertEqual(root_result["errorCode"], "AI_JSON_ROOT_INVALID")
        self.assertEqual(missing_result["errorCode"], "AI_JSON_DETAILS_INVALID")
        self.assertEqual(type_result["errorCode"], "AI_JSON_DETAILS_INVALID")

    def test_parse_truncated_json_reports_actionable_diagnostics(self):
        truncated = (
            '{"schemaVersion":"1.0","reviewConclusion":"待确认","details":['
            '{"issueTitle":"金额不一致","riskLevel":"红色风险",'
            '"description":"分项合计与总额不一致。"}'
        )

        result = self.mod.parse_ai_review_text(truncated)

        self.assertFalse(result["parseSuccess"], result)
        self.assertEqual(result["errorCode"], "AI_JSON_INVALID")
        self.assertEqual(result["errorMessage"], "AI返回的JSON疑似被截断")
        self.assertTrue(result["jsonLikelyTruncated"])
        self.assertEqual(result["jsonResponseChars"], len(truncated))
        self.assertGreaterEqual(result["jsonErrorPosition"], len(truncated) - 1)
        self.assertGreater(result["jsonErrorLine"], 0)
        self.assertGreater(result["jsonErrorColumn"], 0)

    def test_read_deap_ai_text_selects_complete_json_instead_of_joining_messages(self):
        json_text = json.dumps({
            "schemaVersion": "1.0",
            "reviewConclusion": "通过",
            "details": [],
        }, ensure_ascii=False)
        response = {
            "output": [
                {
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": json_text}],
                },
                {
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "补充说明"}],
                },
            ],
        }

        self.assertEqual(self.mod.read_deap_ai_text(response), json_text)

    def test_read_deap_ai_text_keeps_malformed_json_for_diagnostics(self):
        malformed_json = '{"schemaVersion":"1.0","details":[}'
        response = {
            "output": [
                {
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": malformed_json}],
                },
                {
                    "role": "assistant",
                    "content": [{
                        "type": "output_text",
                        "text": "这是一段比JSON更长的解释文字，但它不能替代待诊断的JSON响应。" * 4,
                    }],
                },
            ],
        }

        self.assertEqual(self.mod.read_deap_ai_text(response), malformed_json)

    def test_parse_json_accepts_literal_newline_inside_string_value(self):
        text = (
            '{"schemaVersion":"1.0","reviewConclusion":"通过","details":['
            '{"issueTitle":"说明换行","riskLevel":"蓝色提示",'
            '"description":"第一行\n第二行","handleType":"人工确认"}]}'
        )

        result = self.mod.parse_ai_review_text(text)

        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["details"][0]["description"], "第一行\n第二行")
        self.assertTrue(result["jsonRelaxedControlChars"])

    def test_parse_json_selects_last_valid_object_when_two_objects_are_returned(self):
        first = json.dumps({
            "schemaVersion": "1.0",
            "reviewConclusion": "通过",
            "details": [],
        }, ensure_ascii=False)
        second = json.dumps({
            "schemaVersion": "1.0",
            "reviewConclusion": "待确认",
            "details": [{
                "issueTitle": "第二份结果",
                "riskLevel": "黄色预警",
                "description": "模型在同一响应中返回了修正后的第二个JSON。",
            }],
        }, ensure_ascii=False)

        result = self.mod.parse_ai_review_text(first + "\n" + second)

        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["details"][0]["issueTitle"], "第二份结果")
        self.assertEqual(result["jsonDecodedObjectCount"], 2)
        self.assertTrue(result["jsonMultipleObjects"])
        self.assertFalse(result["jsonTrailingContentIgnored"])

    def test_parse_json_uses_valid_object_before_trailing_explanation(self):
        first = json.dumps({
            "schemaVersion": "1.0",
            "reviewConclusion": "通过",
            "details": [],
        }, ensure_ascii=False)

        result = self.mod.parse_ai_review_text(first + "\n这是JSON之后的补充说明。")

        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["details"], [])
        self.assertEqual(result["jsonDecodedObjectCount"], 1)
        self.assertFalse(result["jsonMultipleObjects"])
        self.assertTrue(result["jsonTrailingContentIgnored"])
        self.assertGreater(result["jsonTrailingChars"], 0)

    def test_parse_global_review_selects_last_valid_object_when_two_objects_are_returned(self):
        first = json.dumps({
            "documentSummary": "draft",
            "crossChunkDetails": [],
        }, ensure_ascii=False)
        second = json.dumps({
            "documentSummary": "corrected",
            "crossChunkDetails": [{
                "issueTitle": "cross chunk amount conflict",
                "riskLevel": "\u9ec4\u8272\u9884\u8b66",
                "rule": "F2",
                "location": "section 1 / section 4",
                "originalSnippet": "100000 / 200000",
                "description": "two amounts describe the same project",
                "suggestion": "confirm and use one amount",
                "handleType": "\u4eba\u5de5\u786e\u8ba4",
            }],
        }, ensure_ascii=False)

        result = self.mod.parse_global_review_text(first + "\n" + second)

        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["documentSummary"], "corrected")
        self.assertEqual(result["details"][0]["issueTitle"], "cross chunk amount conflict")
        self.assertEqual(result["jsonDecodedObjectCount"], 2)
        self.assertEqual(result["jsonSelectedObjectIndex"], 1)
        self.assertTrue(result["jsonMultipleObjects"])
        self.assertFalse(result["jsonTrailingContentIgnored"])

    def test_parse_accepts_single_outer_json_code_fence_but_not_explanatory_text(self):
        payload = {
            "schemaVersion": "1.0",
            "reviewConclusion": "通过",
            "redCount": 0,
            "yellowCount": 0,
            "blueCount": 0,
            "details": [],
        }
        fenced = "```json\n{}\n```".format(json.dumps(payload, ensure_ascii=False))

        fenced_result = self.mod.parse_ai_review_text(fenced)
        prefixed_result = self.mod.parse_ai_review_text(
            "以下是结果：\n{}".format(json.dumps(payload, ensure_ascii=False))
        )

        self.assertTrue(fenced_result["parseSuccess"], fenced_result)
        self.assertEqual(fenced_result["parseProtocol"], "json-v1")
        self.assertFalse(prefixed_result["parseSuccess"], prefixed_result)

    def test_parse_rejects_unknown_json_schema_version(self):
        result = self.mod.parse_ai_review_text(json.dumps({
            "schemaVersion": "2.0",
            "details": [],
        }, ensure_ascii=False))

        self.assertFalse(result["parseSuccess"], result)
        self.assertEqual(result["errorCode"], "AI_JSON_SCHEMA_VERSION_UNSUPPORTED")

    def test_parse_optional_document_summary(self):
        text = (
            "【审查结论】\n通过\n\n"
            "【正文摘要】\n申请采购测试设备以保障项目交付。\n\n"
            "【风险摘要】\n未发现明显风险。\n\n"
            "【风险统计】\n红色风险：0项\n黄色预警：0项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
        )
        result = self.mod.parse_ai_review_text(text)
        self.assertTrue(result["parseSuccess"])
        self.assertEqual(result["reviewConclusion"], "通过")
        self.assertEqual(result["documentSummary"], "申请采购测试设备以保障项目交付。")

    def test_parse_document_summary_cleans_unrelated_punctuation(self):
        text = (
            "【审查结论】\n通过\n\n"
            "【正文摘要】\n### **正文摘要：**\n- 【申请采购测试设备以保障项目交付。】###🔴\n\n"
            "【风险摘要】\n未发现明显风险。\n\n"
            "【风险统计】\n红色风险：0项\n黄色预警：0项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
        )
        result = self.mod.parse_ai_review_text(text)
        self.assertTrue(result["parseSuccess"])
        self.assertEqual(result["documentSummary"], "申请采购测试设备以保障项目交付。")
        for token in ("#", "*", "【", "】", "🔴"):
            self.assertNotIn(token, result["documentSummary"])

    def test_normalize_document_summary_trims_trailing_noise_after_limit(self):
        raw = "摘要：" + ("测试事项" * 20) + "，###"
        result = self.mod.normalize_document_summary(raw)
        self.assertLessEqual(len(result), self.mod.DOCUMENT_SUMMARY_MAX_CHARS)
        self.assertNotRegex(result, r"[，,；;：:#*_`~\\-]$")

    def test_normalize_document_summary_removes_trailing_section_marker_fragment(self):
        raw = "因存储芯片供应紧张、价格持续上涨，申请对多款物料进行战略采购储备，并免除部分供应商质量保证金。，【审"
        result = self.mod.normalize_document_summary(raw)
        self.assertLessEqual(len(result), self.mod.DOCUMENT_SUMMARY_MAX_CHARS)
        self.assertNotIn("【", result)
        self.assertNotIn("审", result[-1:])
        self.assertNotRegex(result, r"[，,；;：:#*_`~\\-]$")

    def test_parse_document_summary_stops_before_out_of_order_conclusion_marker(self):
        text = (
            "【正文摘要】\n因存储芯片供应紧张、价格持续上涨，申请对多款物料进行战略采购储备，并免除部分供应商质量保证金。\n"
            "【审查结论】\n通过\n\n"
            "【风险摘要】\n未发现明显风险。\n\n"
            "【风险统计】\n红色风险：0项\n黄色预警：0项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
        )
        result = self.mod.parse_ai_review_text(text)
        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["reviewConclusion"], "通过")
        self.assertNotIn("【审查结论】", result["documentSummary"])
        self.assertNotIn("【审", result["documentSummary"])

    def test_parse_recounts_risks_and_preserves_snippet_for_review(self):
        text = (
            "【审查结论】\n通过\n\n"
            "【风险摘要】\n存在重大合规问题。\n\n"
            "【风险统计】\n红色风险：0项\n黄色预警：0项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
            "1. 问题标题：缺少审批依据\n"
            "   风险等级：红色风险\n"
            "   对应规则：请示事项应说明依据\n"
            "   问题位置：正文第一段\n"
            "   原文片段：这里是原文\n"
            "   问题说明：未说明依据\n"
            "   修改建议：补充依据\n"
            "   建议处理方式：修改后再提交\n"
            "2. 问题标题：措辞不够明确\n"
            "   风险等级：黄色预警\n"
            "   对应规则：表达应清晰\n"
            "   问题位置：正文第二段\n"
            "   原文片段：这里也是原文\n"
            "   问题说明：表述模糊\n"
            "   修改建议：明确责任部门\n"
            "   建议处理方式：人工确认\n"
        )
        result = self.mod.parse_ai_review_text(text)
        self.assertTrue(result["parseSuccess"])
        self.assertEqual(result["reviewConclusion"], "建议退回修改")
        self.assertEqual(result["redCount"], 1)
        self.assertEqual(result["yellowCount"], 1)
        self.assertEqual(result["details"][0]["location"], "正文第一段")
        self.assertEqual(result["details"][0]["originalSnippet"], "这里是原文")
        self.assertEqual(result["details"][1]["location"], "正文第二段")
        self.assertEqual(result["details"][1]["originalSnippet"], "这里也是原文")

    def test_parse_removes_ai_reference_metadata_before_writeback(self):
        text = (
            "【审查结论】\n待确认\n\n"
            "【风险摘要】\n存在一项预算依据提示。\n参考来源：预算制度.pdf\ncitation: file-001\n\n"
            "【风险统计】\n红色风险：0项\n黄色预警：1项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
            "1. 问题标题：预算依据需人工复核\n"
            "   风险等级：黄色预警\n"
            "   对应规则：B5 预算关联提示\n"
            "   source: 预算制度.pdf\n"
            "   问题位置：正文第3段\n"
            "   问题说明：涉及预算调整但依据不够明确。（来源：预算制度.pdf）\n"
            "   修改建议：补充预算调整依据或说明。\n"
            "   文件引用：预算制度.pdf\n"
            "   建议处理方式：人工确认\n"
        )
        result = self.mod.parse_ai_review_text(text)
        self.assertTrue(result["parseSuccess"], result)
        visible_json = json.dumps(result, ensure_ascii=False)
        for forbidden in ("参考来源", "citation", "source", "文件引用", "预算制度.pdf"):
            self.assertNotIn(forbidden, visible_json)
        self.assertEqual(
            result["riskSummary"],
            "共发现1项风险问题，其中红色风险0项、黄色预警1项、蓝色提示0项；主要问题：预算依据需人工复核。",
        )
        self.assertEqual(result["details"][0]["rule"], "B5 预算关联提示")
        self.assertEqual(result["details"][0]["description"], "涉及预算调整但依据不够明确。")
        self.assertEqual(result["details"][0]["suggestion"], "补充预算调整依据或说明。")

    def test_parse_drops_unlabeled_reasoning_after_corresponding_rule(self):
        text = (
            "【审查结论】\n待确认\n\n"
            "【风险摘要】\n存在一项金额指标风险。\n\n"
            "【风险统计】\n红色风险：0项\n黄色预警：1项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
            "1. 问题标题：金额类指标使用百分比\n"
            "   风险等级：黄色预警\n"
            "   对应规则：D1 财务指标规范性\n"
            "   （注：根据规则速览及典型表述推断，虽参考资料未直接展示 D1 详情。）\n"
            "   修正：经再次核查，本轮资料未包含 D1 规则详细内容。\n"
            "   问题位置：正文第3段\n"
            "   原文片段：综合可控利润27%\n"
            "   问题说明：原文使用百分比表述金额类指标。\n"
            "   修改建议：按规则要求修改指标表述。\n"
            "   建议处理方式：人工确认\n"
        )
        result = self.mod.parse_ai_review_text(text)

        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["details"][0]["rule"], "D1 财务指标规范性")
        self.assertNotIn("规则速览", result["details"][0]["rule"])
        self.assertNotIn("再次核查", result["details"][0]["rule"])
        self.assertEqual(result["details"][0]["location"], "正文第3段")
        self.assertEqual(result["details"][0]["description"], "原文使用百分比表述金额类指标。")

    def test_parse_drops_unknown_unlabeled_line_after_description(self):
        text = (
            "【审查结论】\n待确认\n\n"
            "【风险摘要】\n存在一项金额表达风险。\n\n"
            "【风险统计】\n红色风险：1项\n黄色预警：0项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
            "1. 问题标题：金额表达缺少完整单位\n"
            "   风险等级：红色风险\n"
            "   对应规则：K3 金额、币种及计量单位完整规范\n"
            "   问题位置：正文第二段\n"
            "   原文片段：32万\n"
            "   问题说明：金额单位表达不完整。\n"
            "   这是一行没有字段标签的额外文本。\n"
            "   修改建议：补充完整币种和计量单位。\n"
            "   建议处理方式：修改后再提交\n"
        )

        result = self.mod.parse_ai_review_text(text)

        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["reviewConclusion"], "建议退回修改")
        self.assertEqual(len(result["details"]), 1)
        self.assertEqual(result["details"][0]["description"], "金额单位表达不完整。")
        self.assertEqual(result["droppedDetailReasons"]["unlabeledLine"], 1)

    def test_parse_drops_known_meta_analysis_lines_after_description(self):
        text = (
            "【审查结论】\n待确认\n\n"
            "【风险摘要】\n存在一项金额表达风险。\n\n"
            "【风险统计】\n红色风险：1项\n黄色预警：0项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
            "1. 问题标题：金额表达缺少完整单位\n"
            "   风险等级：红色风险\n"
            "   对应规则：K3 金额、币种及计量单位完整规范\n"
            "   问题位置：正文第二段\n"
            "   原文片段：32万\n"
            "   问题说明：金额单位表达不完整。\n"
            "   重新审视K3触发条件：需要检查是否遗漏完整单位。\n"
            "   让我们寻找K3风险。正文中是否有其他类似表达？\n"
            "   是否还有其他红色风险？\n"
            "   经查，下面继续思考附件风险。\n"
            "   思考：还需要逐项复核其他规则。\n"
            "   修改建议：补充完整币种和计量单位。\n"
            "   建议处理方式：修改后再提交\n"
        )

        result = self.mod.parse_ai_review_text(text)

        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["details"][0]["description"], "金额单位表达不完整。")
        visible = json.dumps(result["details"], ensure_ascii=False)
        for forbidden in ("重新审视", "让我们", "是否还有", "经查", "思考"):
            self.assertNotIn(forbidden, visible)

    def test_parse_removes_inline_meta_analysis_tail_from_description(self):
        text = (
            "【审查结论】\n待确认\n\n"
            "【风险摘要】\n存在一项金额表达风险。\n\n"
            "【风险统计】\n红色风险：1项\n黄色预警：0项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
            "1. 问题标题：金额表达缺少完整单位\n"
            "   风险等级：红色风险\n"
            "   对应规则：K3 金额、币种及计量单位完整规范\n"
            "   问题位置：正文第二段\n"
            "   原文片段：32万\n"
            "   问题说明：金额单位表达不完整。让我们继续检查是否还有其他红色风险。\n"
            "   修改建议：补充完整币种和计量单位。\n"
            "   建议处理方式：修改后再提交\n"
        )

        result = self.mod.parse_ai_review_text(text)

        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["details"][0]["description"], "金额单位表达不完整。")

    def test_call_and_parse_ai_review_retries_invalid_json_then_accepts_valid_json(self):
        malformed = '{"schemaVersion":"1.0","details":['
        valid = json.dumps({
            "schemaVersion": "1.0",
            "reviewConclusion": "通过",
            "redCount": 0,
            "yellowCount": 0,
            "blueCount": 0,
            "details": [],
        }, ensure_ascii=False)
        responses = [malformed, valid]
        inputs = []

        def fake_call_dingtalk_ai(input_text, **kwargs):
            inputs.append(input_text)
            return responses.pop(0)

        self.mod.call_dingtalk_ai = fake_call_dingtalk_ai

        ai_text, parsed = self.mod.call_and_parse_ai_review(
            "原始审查输入",
            request_id="parse-retry-001",
            payload={"requestId": "parse-retry-001"},
        )

        self.assertEqual(ai_text, valid)
        self.assertTrue(parsed["parseSuccess"], parsed)
        self.assertEqual(len(inputs), 2)
        self.assertEqual(inputs[0], "原始审查输入")
        self.assertIn("上一次输出格式不合格", inputs[1])
        self.assertIn("推理过程", inputs[1])
        self.assertIn('"schemaVersion":"1.0"', inputs[1])
        self.assertIn('"details":[]', inputs[1])

    def test_call_and_parse_ai_review_uses_compact_retry_for_truncated_json(self):
        truncated = (
            '{"schemaVersion":"1.0","reviewConclusion":"待确认","details":['
            '{"issueTitle":"金额不一致","riskLevel":"红色风险",'
            '"description":"分项合计与总额不一致。"}'
        )
        valid = json.dumps({
            "schemaVersion": "1.0",
            "reviewConclusion": "待确认",
            "details": [{
                "issueTitle": "金额不一致",
                "riskLevel": "红色风险",
                "description": "分项合计与总额不一致。",
            }],
        }, ensure_ascii=False)
        responses = [truncated, valid]
        inputs = []

        def fake_call_dingtalk_ai(input_text, **kwargs):
            inputs.append(input_text)
            return responses.pop(0)

        self.mod.call_dingtalk_ai = fake_call_dingtalk_ai

        _, parsed = self.mod.call_and_parse_ai_review("综合错误公文")

        self.assertTrue(parsed["parseSuccess"], parsed)
        self.assertEqual(len(inputs), 2)
        self.assertIn("上一响应疑似因内容过长被截断", inputs[1])
        self.assertNotIn("details最多输出", inputs[1])
        self.assertIn("details必须完整列出所有实际命中的不同风险", inputs[1])
        self.assertIn("优先保留红色风险", inputs[1])

    def test_call_and_parse_ai_review_does_not_retry_partial_detail_filtering(self):
        inputs = []
        response = json.dumps({
            "schemaVersion": "1.0",
            "reviewConclusion": "通过",
            "details": [
                {
                    "issueTitle": "保留项",
                    "riskLevel": "蓝色提示",
                    "description": "这是有效明细。",
                    "handleType": "人工确认",
                },
                {
                    "issueTitle": "删除项",
                    "riskLevel": "黄色预警",
                },
            ],
        }, ensure_ascii=False)
        self.mod.call_dingtalk_ai = lambda input_text, **kwargs: inputs.append(input_text) or response

        _, parsed = self.mod.call_and_parse_ai_review("原始审查输入")

        self.assertTrue(parsed["parseSuccess"], parsed)
        self.assertEqual(len(inputs), 1)
        self.assertEqual(len(parsed["details"]), 1)
        self.assertEqual(parsed["droppedReviewDetailsCount"], 1)

    def test_call_and_parse_ai_review_returns_failure_after_two_invalid_json_responses(self):
        inputs = []
        self.mod.call_dingtalk_ai = lambda input_text, **kwargs: inputs.append(input_text) or "{"

        _, parsed = self.mod.call_and_parse_ai_review("原始审查输入")

        self.assertFalse(parsed["parseSuccess"], parsed)
        self.assertEqual(parsed["errorCode"], "AI_JSON_INVALID")
        self.assertEqual(len(inputs), 2)

    def test_parse_removes_inline_reasoning_from_corresponding_rule(self):
        text = (
            "【审查结论】\n待确认\n\n"
            "【风险摘要】\n存在一项金额指标风险。\n\n"
            "【风险统计】\n红色风险：0项\n黄色预警：1项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
            "1. 问题标题：金额类指标使用百分比\n"
            "   风险等级：黄色预警\n"
            "   对应规则：D1 财务指标规范性（注：根据规则速览及典型表述推断。）\n"
            "   问题位置：正文第3段\n"
            "   原文片段：综合可控利润27%\n"
            "   问题说明：原文使用百分比表述金额类指标。\n"
            "   修改建议：按规则要求修改指标表述。\n"
            "   建议处理方式：人工确认\n"
        )
        result = self.mod.parse_ai_review_text(text)

        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["details"][0]["rule"], "D1 财务指标规范性")
        self.assertNotIn("规则速览", result["details"][0]["rule"])

    def test_parse_removes_multiline_alidocs_reference_blocks(self):
        text = (
            "【审查结论】\n待确认\n\n"
            "【风险摘要】\n存在一项预算科目调剂提示。\n\n"
            "【风险统计】\n红色风险：0项\n黄色预警：1项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
            "1. 问题标题：预算科目调剂审批依据需确认\n"
            "   风险等级：黄色预警\n"
            "   对应规则：预算调整需有审批依据\n"
            "   问题位置：正文相关段落\n"
            "   问题说明：文中提及从软件使用费科目调整预算至会展费科目，但未说明是否已履行内部预算调整审批流程。\n"
            "   修改建议：补充预算调整的审批依据或说明该调整已获相关授权。\n"
            "1. [审查标准与规则知识文档]\n"
            "(https://alidocs.dingtalk.com/i/\n"
            "nodes/lyQod3RxJKv57MjRU\n"
            "4R3QggwVkb4Mw9r)\n"
            "2. [附件：部门全称呼和公司\n"
            "主体]\n"
            "(https://alidocs.dingtalk.com/i/\n"
            "nodes/YMyQA2dXW7rkxz6G\n"
            "h5jaZAx68zIwrZqb)\n"
            "   建议处理方式：人工确认\n"
        )
        result = self.mod.parse_ai_review_text(text)
        self.assertTrue(result["parseSuccess"], result)
        visible_json = json.dumps(result, ensure_ascii=False)
        for forbidden in ("审查标准与规则知识文档", "alidocs", "nodes/", "部门全称呼", "h5jaZAx68zIwrZqb"):
            self.assertNotIn(forbidden, visible_json)
        self.assertEqual(result["details"][0]["suggestion"], "补充预算调整的审批依据或说明该调整已获相关授权。")
        self.assertEqual(result["details"][0]["handleType"], "人工确认")

    def test_parse_normalizes_no_red_summary_and_notify_message(self):
        text = (
            "【审查结论】\n建议退回修改\n\n"
            "【风险摘要】\n存在红色风险：金额表述虽含币种和单位，但部门名称使用不规范；另有多项黄色预警涉及预算调整依据不足、附件缺失等。\n\n"
            "【风险统计】\n红色风险：0项\n黄色预警：3项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
            "1. 问题标题：部门名称需规范\n"
            "   风险等级：黄色预警\n"
            "   对应规则：部门名称应使用全称\n"
            "   问题位置：正文第1段\n"
            "   问题说明：部门名称使用不规范。\n"
            "   修改建议：补充部门全称。\n"
            "2. 问题标题：预算调整依据需补充\n"
            "   风险等级：黄色预警\n"
            "   对应规则：预算调整需说明依据\n"
            "   问题位置：正文第2段\n"
            "   问题说明：预算调整依据不足。\n"
            "   修改建议：补充预算调整依据。\n"
            "3. 问题标题：附件需补齐\n"
            "   风险等级：黄色预警\n"
            "   对应规则：附件应完整\n"
            "   问题位置：附件清单\n"
            "   问题说明：缺少必要附件。\n"
            "   修改建议：补齐附件。\n"
        )
        result = self.mod.parse_ai_review_text(text)
        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["reviewConclusion"], "待确认")
        self.assertEqual(result["redCount"], 0)
        self.assertEqual(result["yellowCount"], 3)
        self.assertEqual(
            result["riskSummary"],
            "共发现3项风险问题，其中红色风险0项、黄色预警3项、蓝色提示0项；"
            "主要问题：部门名称需规范；预算调整依据需补充；附件需补齐。",
        )

        _, content = self.mod.build_notify_message(
            {"documentTitle": "测试请示", "documentType": "请示", "requestId": "req-no-red-001"},
            result,
            "pass_to_review",
            False,
        )
        self.assertIn("审查结论：待确认", content)
        self.assertIn("后续流转：进入审核", content)
        self.assertIn("风险统计：红0 / 黄3 / 蓝0", content)
        self.assertNotIn("存在红色风险", content)

    def test_notify_message_prefers_process_detail_link(self):
        payload = {
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "037f00a2-1c2a-48fb-af6a-b8572c9efcc2",
            "processInstanceId": "PROC-NOTIFY-001",
            "documentTitle": "测试请示",
            "documentType": "请示",
            "corpid": "dingb7b711325c4be8aa35c2f4657eb6378f",
            "timestamp": "1781083858766",
            "dtcode": "b96095c70def3eb6a8ecdd0b9c93721f",
            "formDetailUrl": (
                "https://lqm1bd.aliwork.com/APP_HL6JOAPZ663QR164WQNM/formDetail/"
                "FORM-579A4A3E99314C77847A8924A5DEAFD4YHCX?formInstId=037f00a2-1c2a-48fb-af6a-b8572c9efcc2"
            ),
        }
        parsed = {
            "reviewConclusion": "待确认",
            "riskSummary": "存在黄色提示。",
            "redCount": 0,
            "yellowCount": 1,
            "blueCount": 0,
            "details": [],
        }
        _, content = self.mod.build_notify_message(payload, parsed, "pass_to_review", False)
        self.assertIn("/processDetail?", content)
        self.assertIn("formInstId=037f00a2-1c2a-48fb-af6a-b8572c9efcc2", content)
        self.assertIn("dd_nav_bgcolor=FF0089ff", content)
        self.assertIn("corpid=dingb7b711325c4be8aa35c2f4657eb6378f", content)
        self.assertIn("dd_addcookie=true", content)
        self.assertIn("timestamp=1781083858766", content)
        self.assertIn("showShareInPcSlide=true", content)
        self.assertIn("dtcode=b96095c70def3eb6a8ecdd0b9c93721f", content)
        self.assertNotIn("procInsId=PROC-NOTIFY-001", content)
        self.assertNotIn("/formDetail/", content)

    def test_notify_message_uses_explicit_process_detail_link(self):
        process_url = (
            "https://lqm1bd.aliwork.com/APP_HL6JOAPZ663QR164WQNM/processDetail?"
            "formInstId=037f00a2-1c2a-48fb-af6a-b8572c9efcc2&dd_nav_bgcolor=FF0089ff&corpid=dingb7"
        )
        payload = {
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "037f00a2-1c2a-48fb-af6a-b8572c9efcc2",
            "processInstanceId": "PROC-OTHER-001",
            "documentTitle": "测试请示",
            "documentType": "请示",
            "processDetailUrl": process_url,
        }
        parsed = {
            "reviewConclusion": "通过",
            "riskSummary": "无",
            "redCount": 0,
            "yellowCount": 0,
            "blueCount": 0,
            "details": [],
        }
        _, content = self.mod.build_notify_message(payload, parsed, "pass_to_review", False)
        self.assertIn("查看详情：{}".format(process_url), content)

    def test_parse_allows_incomplete_detail_fields(self):
        text = (
            "【审查结论】\n建议退回修改\n\n"
            "【风险摘要】\nAI 返回了一条字段不完整的明细。\n\n"
            "【风险统计】\n红色风险：0项\n黄色预警：1项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
            "1. 问题标题：缺少依据说明\n"
            "   风险等级：黄色预警\n"
            "   问题说明：请示事项缺少必要依据\n"
        )
        result = self.mod.parse_ai_review_text(text)
        self.assertTrue(result["parseSuccess"])
        self.assertEqual(result["yellowCount"], 1)
        self.assertEqual(result["reviewConclusion"], "待确认")
        self.assertEqual(result["details"][0]["rule"], "AI未返回对应规则")
        self.assertEqual(result["details"][0]["location"], "正文")
        self.assertEqual(result["details"][0]["suggestion"], "请人工复核并完善")
        self.assertEqual(result["details"][0]["handleType"], "人工确认")

    def test_parse_accepts_icon_risk_level_format(self):
        text = (
            "【审查结论】\n建议退回修改\n\n"
            "【风险摘要】\n存在金额表述风险，并有预算复核和表达优化提示。\n\n"
            "【风险统计】\n⛔红色风险：1项\n⚠️黄色预警：1项\nℹ️蓝色提示：1项\n\n"
            "【审查明细】\n"
            "1. **问题标题**：金额表述不规范\n"
            "   **风险等级**：⛔高\n"
            "   **对应规则**：K3 金额完整规范\n"
            "   **问题位置**：正文第2段\n"
            "   **问题说明**：金额表述未统一为人民币金额格式。\n"
            "   **修改建议**：统一调整为人民币金额格式。\n"
            "2. 问题标题：预算依据需人工复核\n"
            "   风险等级：⚠️中\n"
            "   对应规则：B5 预算关联提示\n"
            "   问题位置：正文第3段\n"
            "   问题说明：涉及预算调整但依据不够明确。\n"
            "   修改建议：补充预算调整依据或说明。\n"
            "3. 问题标题：表达可进一步压缩\n"
            "   风险等级：ℹ️低\n"
            "   对应规则：L1 语言简洁规范\n"
            "   问题位置：正文第1段\n"
            "   问题说明：个别表述略显重复。\n"
            "   修改建议：适当压缩重复表达。\n"
        )
        result = self.mod.parse_ai_review_text(text)
        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["redCount"], 1)
        self.assertEqual(result["yellowCount"], 1)
        self.assertEqual(result["blueCount"], 0)
        self.assertEqual(result["details"][0]["riskLevel"], "红色风险")
        self.assertEqual(result["details"][1]["riskLevel"], "黄色预警")
        self.assertEqual(len(result["details"]), 2)
        self.assertEqual(
            result["riskStatsText"],
            "【风险统计】\n🔴 红色风险：1项\n⚠️ 黄色预警：1项\nℹ️ 蓝色提示：0项",
        )

    def test_format_risk_level_uses_backend_mapping_and_fallback(self):
        old_format = os.environ.get("YIDA_RISK_LEVEL_FORMAT")
        old_enabled = os.environ.get("YIDA_RISK_LEVEL_EMOJI_ENABLED")
        try:
            os.environ.pop("YIDA_RISK_LEVEL_FORMAT", None)
            os.environ.pop("YIDA_RISK_LEVEL_EMOJI_ENABLED", None)
            self.assertEqual(self.mod.formatRiskLevel("red"), "🔴 红色风险")
            self.assertEqual(self.mod.formatRiskLevel("yellow"), "⚠️ 黄色预警")
            self.assertEqual(self.mod.formatRiskLevel("blue"), "ℹ️ 蓝色提示")
            self.assertEqual(
                self.mod.buildRiskStatsText({"redCount": 1, "yellowCount": 2, "blueCount": 3}),
                "【风险统计】\n🔴 红色风险：1项\n⚠️ 黄色预警：2项\nℹ️ 蓝色提示：3项",
            )

            os.environ["YIDA_RISK_LEVEL_FORMAT"] = "bracket"
            self.assertEqual(self.mod.formatRiskLevel("red"), "【红色风险】")
            self.assertEqual(
                self.mod.buildRiskStatsText({"redCount": 1, "yellowCount": 0, "blueCount": 0}),
                "【风险统计】\n【红色风险】：1项\n【黄色预警】：0项\n【蓝色提示】：0项",
            )
        finally:
            restore_env("YIDA_RISK_LEVEL_FORMAT", old_format)
            restore_env("YIDA_RISK_LEVEL_EMOJI_ENABLED", old_enabled)

    def test_text_cleaning_preserves_risk_level_symbols(self):
        text = " 🔴 红色风险\n⚠️ 黄色预警\nℹ️ 蓝色提示 "
        self.assertEqual(self.mod.normalize_text(text), "🔴 红色风险\n⚠️ 黄色预警\nℹ️ 蓝色提示")
        cleaned = self.mod.clean_ai_reference_text(text + "\n参考来源：制度.pdf")
        self.assertIn("🔴 红色风险", cleaned)
        self.assertIn("⚠️ 黄色预警", cleaned)
        self.assertIn("ℹ️ 蓝色提示", cleaned)
        self.assertNotIn("参考来源", cleaned)

    def test_parse_recounts_when_ai_stats_conflict_with_medium_detail(self):
        text = (
            "【审查结论】\n待确认\n\n"
            "【风险摘要】\n未提供具体请示文件内容，无法开展实质性审查。\n\n"
            "【风险统计】\n⛔红色风险：0项\n⚠️黄色预警：0项\nℹ️蓝色提示：0项\n\n"
            "【审查明细】\n"
            "1. 问题标题：请示文件内容缺失\n"
            "   风险等级：⚠️ 中\n"
            "   对应规则：F2 要素完整性\n"
            "   问题位置：全文\n"
            "   原文片段：（无）\n"
            "   问题说明：用户未提供公文正文，无法执行规范性、逻辑性或风险性审查。\n"
            "   修改建议：请补充完整的请示文件内容后重新提交。\n"
            "   建议处理方式：建议退回起草人，补充完整材料后重新提交。\n"
        )
        result = self.mod.parse_ai_review_text(text)
        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["reviewConclusion"], "待确认")
        self.assertEqual(result["redCount"], 0)
        self.assertEqual(result["yellowCount"], 1)
        self.assertEqual(result["blueCount"], 0)
        self.assertEqual(result["details"][0]["riskLevel"], "黄色预警")

    def test_parse_accepts_high_medium_low_stats_labels(self):
        text = (
            "【审查结论】\n待确认\n\n"
            "【风险摘要】\n存在一项需人工复核的问题。\n\n"
            "【风险统计】\n⛔高：0项\n⚠️中：1项\nℹ️低：0项\n\n"
            "【审查明细】\n"
            "1. 问题标题：预算依据需人工复核\n"
            "   风险等级：中风险\n"
            "   对应规则：B5 预算关联提示\n"
            "   问题位置：正文第3段\n"
            "   问题说明：涉及预算调整但依据不够明确。\n"
            "   修改建议：补充预算调整依据或说明。\n"
        )
        result = self.mod.parse_ai_review_text(text)
        self.assertTrue(result["parseSuccess"], result)
        self.assertEqual(result["yellowCount"], 1)
        self.assertEqual(result["details"][0]["riskLevel"], "黄色预警")

    def test_call_ai_posts_deap_request_and_reads_output_text(self):
        old_api_key = os.environ.get("DEAP_AI_API_KEY")
        old_assistant_id = os.environ.get("DEAP_AI_ASSISTANT_ID")
        old_union_id = os.environ.get("DEAP_AI_UNION_ID")
        old_endpoint = os.environ.get("DEAP_AI_ENDPOINT")
        calls = []

        def fake_http_post(url, headers=None, json_body=None, timeout_seconds=None, **kwargs):
            calls.append((url, headers, json_body, timeout_seconds))
            return FakeResponse(200, {
                "id": "thread-001",
                "output": [
                    {
                        "role": "assistant",
                        "status": "completed",
                        "content": {
                            "type": "output_text",
                            "text": "【审查结论】\n通过\n\n【风险摘要】\n无\n\n【风险统计】\n红色风险：0项\n黄色预警：0项\n蓝色提示：0项\n\n【审查明细】\n",
                        },
                    }
                ],
            })

        try:
            os.environ["DEAP_AI_API_KEY"] = "deap-key"
            os.environ["DEAP_AI_ASSISTANT_ID"] = "assistant-id"
            os.environ["DEAP_AI_UNION_ID"] = "union-env"
            os.environ.pop("DEAP_AI_ENDPOINT", None)
            self.mod.http_post = fake_http_post
            text = self.mod.call_dingtalk_ai("input", payload={"union_id": "union-payload"})
            self.assertIn("【审查结论】", text)
            self.assertEqual(len(calls), 1)
            url, headers, body, timeout_seconds = calls[0]
            self.assertEqual(url, "https://api-deap.dingtalk.com/v1/assistant/responses")
            self.assertEqual(headers["Authorization"], "Bearer deap-key")
            self.assertEqual(headers["Content-Type"], "application/json")
            self.assertEqual(body["input"], "input")
            self.assertEqual(body["union_id"], "union-payload")
            self.assertEqual(body["assistant_id"], "assistant-id")
            self.assertIs(body["stream"], False)
            self.assertEqual(timeout_seconds, 120)
        finally:
            restore_env("DEAP_AI_API_KEY", old_api_key)
            restore_env("DEAP_AI_ASSISTANT_ID", old_assistant_id)
            restore_env("DEAP_AI_UNION_ID", old_union_id)
            restore_env("DEAP_AI_ENDPOINT", old_endpoint)

    def test_call_ai_retries_only_retryable_deap_http_errors(self):
        old_api_key = os.environ.get("DEAP_AI_API_KEY")
        old_assistant_id = os.environ.get("DEAP_AI_ASSISTANT_ID")
        old_union_id = os.environ.get("DEAP_AI_UNION_ID")
        old_retry_attempts = os.environ.get("DEAP_AI_RETRY_ATTEMPTS")
        calls = []
        responses = [
            FakeResponse(429, {"error": {"code": "rateLimitExceeded", "message": "Too many requests"}}, text='{"error":{"code":"rateLimitExceeded"}}'),
            FakeResponse(200, {
                "output": [{
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "【审查结论】\n通过"}],
                }],
            }),
        ]

        def fake_http_post(url, headers=None, json_body=None, timeout_seconds=None, **kwargs):
            calls.append((url, json_body))
            return responses.pop(0)

        try:
            os.environ["DEAP_AI_API_KEY"] = "deap-key"
            os.environ["DEAP_AI_ASSISTANT_ID"] = "assistant-id"
            os.environ["DEAP_AI_UNION_ID"] = "union-env"
            os.environ["DEAP_AI_RETRY_ATTEMPTS"] = "2"
            self.mod.http_post = fake_http_post
            text = self.mod.call_dingtalk_ai("input")
            self.assertIn("【审查结论】", text)
            self.assertEqual(len(calls), 2)
        finally:
            restore_env("DEAP_AI_API_KEY", old_api_key)
            restore_env("DEAP_AI_ASSISTANT_ID", old_assistant_id)
            restore_env("DEAP_AI_UNION_ID", old_union_id)
            restore_env("DEAP_AI_RETRY_ATTEMPTS", old_retry_attempts)

    def test_call_ai_does_not_retry_non_retryable_deap_http_errors(self):
        old_api_key = os.environ.get("DEAP_AI_API_KEY")
        old_assistant_id = os.environ.get("DEAP_AI_ASSISTANT_ID")
        old_union_id = os.environ.get("DEAP_AI_UNION_ID")
        old_retry_attempts = os.environ.get("DEAP_AI_RETRY_ATTEMPTS")
        calls = []

        def fake_http_post(url, headers=None, json_body=None, timeout_seconds=None, **kwargs):
            calls.append((url, json_body))
            return FakeResponse(400, {"error": {"code": "invalidParameter", "message": "User account information needs to be set"}}, text='{"error":{"code":"invalidParameter"}}')

        try:
            os.environ["DEAP_AI_API_KEY"] = "deap-key"
            os.environ["DEAP_AI_ASSISTANT_ID"] = "assistant-id"
            os.environ["DEAP_AI_UNION_ID"] = "union-env"
            os.environ["DEAP_AI_RETRY_ATTEMPTS"] = "3"
            self.mod.http_post = fake_http_post
            with self.assertRaises(self.mod.ReviewError) as ctx:
                self.mod.call_dingtalk_ai("input")
            self.assertEqual(ctx.exception.code, "DEAP_AI_HTTP_ERROR")
            self.assertEqual(len(calls), 1)
        finally:
            restore_env("DEAP_AI_API_KEY", old_api_key)
            restore_env("DEAP_AI_ASSISTANT_ID", old_assistant_id)
            restore_env("DEAP_AI_UNION_ID", old_union_id)
            restore_env("DEAP_AI_RETRY_ATTEMPTS", old_retry_attempts)

    def test_call_ai_missing_deap_env_returns_clear_error(self):
        old_api_key = os.environ.get("DEAP_AI_API_KEY")
        old_assistant_id = os.environ.get("DEAP_AI_ASSISTANT_ID")
        old_union_id = os.environ.get("DEAP_AI_UNION_ID")
        try:
            os.environ.pop("DEAP_AI_API_KEY", None)
            os.environ["DEAP_AI_ASSISTANT_ID"] = "assistant-id"
            os.environ["DEAP_AI_UNION_ID"] = "union-env"
            with self.assertRaises(self.mod.ReviewError) as missing_key:
                self.mod.call_dingtalk_ai("input")
            self.assertIn("DEAP_AI_API_KEY", str(missing_key.exception))

            os.environ["DEAP_AI_API_KEY"] = "deap-key"
            os.environ.pop("DEAP_AI_ASSISTANT_ID", None)
            with self.assertRaises(self.mod.ReviewError) as missing_assistant:
                self.mod.call_dingtalk_ai("input")
            self.assertIn("DEAP_AI_ASSISTANT_ID", str(missing_assistant.exception))

            os.environ["DEAP_AI_ASSISTANT_ID"] = "assistant-id"
            os.environ.pop("DEAP_AI_UNION_ID", None)
            with self.assertRaises(self.mod.ReviewError) as missing_union:
                self.mod.call_dingtalk_ai("input")
            self.assertIn("DEAP_AI_UNION_ID", str(missing_union.exception))
        finally:
            restore_env("DEAP_AI_API_KEY", old_api_key)
            restore_env("DEAP_AI_ASSISTANT_ID", old_assistant_id)
            restore_env("DEAP_AI_UNION_ID", old_union_id)

    def test_normalize_decision_item_result_accepts_markdown_wrapper(self):
        raw = (
            "```json\n"
            "{\"decisionCategories\":["
            "{\"name\":\"数智化转型\",\"role\":\"primary\",\"confidence\":0.91,\"reason\":\"涉及系统建设\",\"evidence\":[\"建设智能审查系统\"]},"
            "{\"name\":\"合规与风控\",\"role\":\"secondary\",\"confidence\":\"72%\",\"reason\":\"涉及合规审查\"}"
            "],\"primaryCategory\":\"数智化转型\",\"categoryNames\":[\"数智化转型\",\"合规与风控\"],"
            "\"decisionLevel\":{\"name\":\"核心决策\",\"confidence\":0.86,\"reason\":\"涉及公司级系统能力建设\"},"
            "\"businessSubstance\":\"建设公文智能审查能力\","
            "\"financeLabelAllowed\":false,\"financeLabelReason\":\"不属于资金安排决策\","
            "\"manualReviewRequired\":false,\"warnings\":[]}\n"
            "```"
        )
        normalized = self.mod.normalize_decision_item_result(raw)
        validated = self.mod.validate_decision_item_result(normalized)
        self.assertTrue(validated["success"], validated)
        self.assertEqual(validated["primaryCategory"], "数智化转型")
        self.assertEqual(
            validated["categoryNames"],
            ["数智化转型", "合规与风控"],
        )
        self.assertEqual(validated["decisionItems"][1]["confidence"], 0.72)
        self.assertEqual(validated["decisionLevel"], "核心决策")
        self.assertFalse(validated["financeLabelAllowed"])
        self.assertIn("公司级系统", validated["decisionLevelReason"])

    def test_normalize_decision_item_result_extracts_first_json_object_from_prose(self):
        raw = (
            "以下为识别结果：\n"
            "{\"categoryNames\":[\"市场与销售\"],"
            "\"decisionLevel\":{\"name\":\"日常事务\",\"reason\":\"常规销售事项\"},"
            "\"manualReviewRequired\":false}"
            "\n请参考。"
        )
        normalized = self.mod.normalize_decision_item_result(raw)
        validated = self.mod.validate_decision_item_result(normalized)
        self.assertTrue(validated["success"], validated)
        self.assertEqual(validated["categoryNames"], ["市场与销售"])
        self.assertEqual(validated["decisionLevel"], "日常事务")

    def test_validate_decision_item_result_dedupes_filters_and_keeps_top_three(self):
        normalized = {
            "success": True,
            "callSuccess": True,
            "parseSuccess": True,
            "decisionItems": [
                {"item": "财务与资金", "confidence": "88%", "basis": "预算"},
                {"item": "非法分类", "confidence": 1, "basis": "不应写入"},
                {"item": "市场与销售", "confidence": 0.5, "basis": "销售"},
                {"item": "财务与资金", "confidence": 0.9, "basis": "更高置信度"},
                {"item": "党的建设", "confidence": 0.4, "basis": "党建"},
                {"item": "法人治理", "confidence": 0.8, "basis": "治理"},
            ],
            "primaryCategory": "财务与资金",
            "decisionLevel": "核心决策",
            "manualReviewRequired": True,
            "summary": "",
        }
        validated = self.mod.validate_decision_item_result(normalized)
        self.assertTrue(validated["success"], validated)
        self.assertEqual(
            validated["categoryNames"],
            ["财务与资金", "市场与销售", "党的建设"],
        )
        self.assertEqual(validated["decisionItems"][0]["confidence"], 0.9)
        self.assertTrue(validated["manualReviewRequired"])
        self.assertIn("invalid decision categories", "\n".join(validated["warnings"]))
        self.assertIn("more than 3", "\n".join(validated["warnings"]))

    def test_validate_decision_item_result_marks_invalid_level_manual_without_rewrite(self):
        validated = self.mod.validate_decision_item_result({
            "success": True,
            "callSuccess": True,
            "parseSuccess": True,
            "decisionItems": [{"item": "数智化转型", "confidence": 0.8}],
            "primaryCategory": "数智化转型",
            "decisionLevel": "重大决策",
            "manualReviewRequired": False,
        })
        self.assertTrue(validated["success"], validated)
        self.assertEqual(validated["categoryNames"], ["数智化转型"])
        self.assertEqual(validated["decisionLevel"], "")
        self.assertTrue(validated["manualReviewRequired"])
        self.assertIn("invalid decisionLevel.name", "\n".join(validated["warnings"]))

    def test_validate_decision_item_result_fails_closed_without_throwing(self):
        validated = self.mod.validate_decision_item_result({
            "success": True,
            "callSuccess": True,
            "parseSuccess": True,
            "decisionItems": [
                {"item": "不在枚举里", "confidence": "not-a-number"},
            ],
        })
        self.assertFalse(validated["success"])
        self.assertEqual(validated["decisionItems"], [])
        self.assertEqual(validated["errorCode"], "DECISION_ITEM_VALIDATE_FAILED")
        self.assertTrue(validated["manualReviewRequired"])

    def test_review_detail_log_includes_decision_category_result(self):
        parsed = {
            "reviewConclusion": "通过",
            "riskSummary": "未发现明显风险。",
            "redCount": 0,
            "yellowCount": 0,
            "blueCount": 0,
            "details": [],
        }
        payload = {
            "_decisionItemResult": {
                "success": True,
                "enabled": True,
                "callSuccess": True,
                "parseSuccess": True,
                "decisionItems": [{"item": "数智化转型", "confidence": 0.88}],
                "categoryNames": ["数智化转型"],
                "primaryCategory": "数智化转型",
                "decisionLevel": "核心决策",
                "financeLabelAllowed": False,
                "manualReviewRequired": False,
                "warnings": ["示例提示"],
                "rawPreview": "{\"categoryNames\":[\"数智化转型\"]}",
            }
        }
        detail = self.mod.review_detail_count_log_detail(parsed, payload)
        decision_log = detail["decisionCategoryResult"]
        self.assertTrue(decision_log["enabled"])
        self.assertTrue(decision_log["callSuccess"])
        self.assertTrue(decision_log["parseSuccess"])
        self.assertEqual(decision_log["primaryCategory"], "数智化转型")
        self.assertEqual(decision_log["categoryNames"], ["数智化转型"])
        self.assertEqual(decision_log["decisionLevel"], "核心决策")
        self.assertFalse(decision_log["financeLabelAllowed"])

    def test_call_decision_item_assistant_uses_reused_deap_config(self):
        old_enabled = os.environ.get("DECISION_ITEM_AI_ENABLED")
        old_api_key = os.environ.get("DEAP_AI_API_KEY")
        old_assistant_id = os.environ.get("DEAP_DECISION_AI_ASSISTANT_ID")
        old_union_id = os.environ.get("DEAP_AI_UNION_ID")
        calls = []

        def fake_http_post(url, headers=None, json_body=None, timeout_seconds=None, **kwargs):
            calls.append((url, headers, json_body, timeout_seconds))
            return FakeResponse(200, {
                "output": [{
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "{\"categoryNames\":[\"数智化转型\"],\"decisionLevel\":{\"name\":\"核心决策\",\"confidence\":0.8},\"manualReviewRequired\":false}"}],
                }],
            })

        try:
            os.environ["DECISION_ITEM_AI_ENABLED"] = "true"
            os.environ["DEAP_AI_API_KEY"] = "deap-key"
            os.environ["DEAP_DECISION_AI_ASSISTANT_ID"] = "decision-assistant"
            os.environ["DEAP_AI_UNION_ID"] = "union-env"
            self.mod.http_post = fake_http_post
            result = self.mod.call_decision_item_assistant_safely({"requestId": "decision-call-001"}, "正文")
            self.assertTrue(result["success"], result)
            self.assertEqual(result["primaryCategory"], "数智化转型")
            self.assertEqual(result["decisionLevel"], "核心决策")
            self.assertEqual(len(calls), 1)
            url, headers, body, timeout_seconds = calls[0]
            self.assertEqual(url, "https://api-deap.dingtalk.com/v1/assistant/responses")
            self.assertEqual(headers["Authorization"], "Bearer deap-key")
            self.assertEqual(body["assistant_id"], "decision-assistant")
            self.assertEqual(body["union_id"], "union-env")
            self.assertIn("决策事项识别 AI 助手", body["input"])
            self.assertIn("事项决策级别", body["input"])
            self.assertEqual(timeout_seconds, 120)
        finally:
            restore_env("DECISION_ITEM_AI_ENABLED", old_enabled)
            restore_env("DEAP_AI_API_KEY", old_api_key)
            restore_env("DEAP_DECISION_AI_ASSISTANT_ID", old_assistant_id)
            restore_env("DEAP_AI_UNION_ID", old_union_id)

    def test_decision_item_assistant_defaults_to_enabled(self):
        old_enabled = os.environ.get("DECISION_ITEM_AI_ENABLED")
        old_api_key = os.environ.get("DEAP_AI_API_KEY")
        old_union_id = os.environ.get("DEAP_AI_UNION_ID")
        try:
            os.environ.pop("DECISION_ITEM_AI_ENABLED", None)
            os.environ.pop("DEAP_AI_API_KEY", None)
            os.environ["DEAP_AI_UNION_ID"] = "union-env"
            result = self.mod.call_decision_item_assistant_safely(
                {"requestId": "decision-default-enabled-001"},
                "body",
            )
            self.assertFalse(result["success"])
            self.assertTrue(result["enabled"])
            self.assertEqual(result["errorCode"], "DECISION_ITEM_CONFIG_MISSING")
        finally:
            restore_env("DECISION_ITEM_AI_ENABLED", old_enabled)
            restore_env("DEAP_AI_API_KEY", old_api_key)
            restore_env("DEAP_AI_UNION_ID", old_union_id)

    def test_call_ai_timeout_retry_and_input_limit_defaults_and_env_override(self):
        old_timeout = os.environ.get("DEAP_AI_TIMEOUT_SECONDS")
        old_retry_attempts = os.environ.get("DEAP_AI_RETRY_ATTEMPTS")
        old_max_chars = os.environ.get("DEAP_AI_MAX_INPUT_CHARS")
        try:
            os.environ.pop("DEAP_AI_TIMEOUT_SECONDS", None)
            os.environ.pop("DEAP_AI_RETRY_ATTEMPTS", None)
            os.environ.pop("DEAP_AI_MAX_INPUT_CHARS", None)
            self.assertEqual(self.mod.configured_deap_ai_timeout_seconds(), 120)
            self.assertEqual(self.mod.configured_deap_ai_retry_attempts(), 3)
            self.assertEqual(self.mod.configured_deap_ai_max_input_chars(), 9000)

            os.environ["DEAP_AI_TIMEOUT_SECONDS"] = "45"
            os.environ["DEAP_AI_RETRY_ATTEMPTS"] = "2"
            os.environ["DEAP_AI_MAX_INPUT_CHARS"] = "9000"
            self.assertEqual(self.mod.configured_deap_ai_timeout_seconds(), 45)
            self.assertEqual(self.mod.configured_deap_ai_retry_attempts(), 2)
            self.assertEqual(self.mod.configured_deap_ai_max_input_chars(), 9000)

            os.environ["DEAP_AI_MAX_INPUT_CHARS"] = "50000"
            self.assertEqual(self.mod.configured_deap_ai_max_input_chars(), 9000)
        finally:
            restore_env("DEAP_AI_TIMEOUT_SECONDS", old_timeout)
            restore_env("DEAP_AI_RETRY_ATTEMPTS", old_retry_attempts)
            restore_env("DEAP_AI_MAX_INPUT_CHARS", old_max_chars)

    def test_rich_text_to_plain_text_extracts_editor_json(self):
        rich_text = [
            {"type": "paragraph", "children": [{"text": "第一段正文"}]},
            {"type": "paragraph", "children": [{"text": "第二段"}, {"insert": {"image": "https://example.com/a.png"}}]},
            {"insert": "\n第三段"},
        ]
        result = self.mod.rich_text_to_plain_text(json.dumps(rich_text, ensure_ascii=False))
        self.assertIn("第一段正文", result)
        self.assertIn("第二段", result)
        self.assertIn("第三段", result)
        self.assertNotIn("example.com", result)

    def test_build_ai_input_text_uses_complete_document_data_as_rag_query(self):
        payload = {
            "companyName": "Company",
            "documentType": "Request",
            "documentTitle": "Title",
            "summary": "Summary",
            "bodyText": "Plain body",
            "bodyHtml": "<p style=\"text-align:center\"><strong>Title</strong></p>",
        }
        result = self.mod.build_ai_input_text(payload)
        self.assertIn("检索要求：", result)
        self.assertIn("<document_data>", result)
        self.assertIn("<title><![CDATA[Title]]></title>", result)
        self.assertIn("<summary><![CDATA[Summary]]></summary>", result)
        self.assertIn("<body><![CDATA[Plain body]]></body>", result)
        self.assertIn("Plain body", result)
        self.assertNotIn("<strong>Title</strong>", result)
        self.assertNotIn("附件一致性审查要求", result)

    def test_build_ai_input_text_prioritizes_related_red_and_specific_rules(self):
        payload = {
            "companyName": "Company",
            "documentType": "请示",
            "documentTitle": "采购付款请示",
            "summary": "申请支付采购款。",
            "bodyText": "设备单价10万元，数量3台，合计20万元。",
        }

        result = self.mod.build_ai_input_text(payload)

        self.assertIn("与当前公文内容相关的红色", result)
        self.assertIn("判定条件最具体的专项规则", result)
        self.assertIn("核验单价、数量、金额", result)
        self.assertIn("不得编造规则编号", result)
        self.assertIn("建议处理方式为“可忽略”", result)
        self.assertIn("取得明确的不一致核验结果", result)
        self.assertIn("联网核验失败、未执行或无结果", result)
        self.assertIn("<body><![CDATA[设备单价10万元，数量3台，合计20万元。]]></body>", result)

    def test_background_review_sends_review_requirements_only_to_review_assistant(self):
        decision_inputs = []
        review_inputs = []
        captured_diagnostics = []
        self.mod.hydrate_formal_payload = lambda payload: None
        self.mod.build_idempotent_result_if_done = lambda payload: None
        self.mod.call_decision_item_assistant_safely = (
            lambda payload, input_text: decision_inputs.append(input_text) or {}
        )
        self.mod.call_dingtalk_ai = lambda input_text, **kwargs: review_inputs.append(input_text) or (
            "【审查结论】\n通过\n\n"
            "【风险摘要】\n无明显风险。\n\n"
            "【风险统计】\n红色风险：0项\n黄色预警：0项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
        )

        def fake_persist(payload, parsed, review_count, return_modify_count):
            captured_diagnostics.append(dict(payload.get("_sourceDiagnostics") or {}))
            return {
                "success": True,
                "status": "completed",
                "routeDecision": "pass_to_review",
                "reviewConclusion": parsed["reviewConclusion"],
                "warnings": [],
            }

        self.mod.persist_success = fake_persist
        self.mod.handle_failure = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("separated AI inputs must not enter failure handling")
        )
        payload = {
            "mode": "formal",
            "requestId": "formal-separated-ai-inputs-001",
            "triggerSource": "yida_process_connector",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SEPARATED-AI-INPUTS",
            "documentType": "请示",
            "documentTitle": "采购付款请示",
            "summary": "申请支付采购款。",
            "bodyText": "设备单价10万元，数量3台，合计20万元。",
            "attachmentTitles": [{"fileName": "采购合同.pdf"}],
            "triggerUserId": "user001",
        }

        self.mod.background_review_job(payload, 1, 0)

        self.assertEqual(len(decision_inputs), 1)
        self.assertEqual(len(review_inputs), 1)
        self.assertIn("【标题】", decision_inputs[0])
        self.assertIn("设备单价10万元，数量3台，合计20万元。", decision_inputs[0])
        self.assertIn("采购合同.pdf", decision_inputs[0])
        self.assertNotIn("检索要求：", decision_inputs[0])
        self.assertNotIn("红色风险优先要求：", decision_inputs[0])
        self.assertNotIn("附件一致性审查要求：", decision_inputs[0])
        self.assertIn("红色风险优先要求：", review_inputs[0])
        self.assertIn("附件一致性审查要求：", review_inputs[0])
        self.assertEqual(captured_diagnostics[0]["parseProtocol"], "legacy-text")
        self.assertEqual(captured_diagnostics[0]["rawDetailCount"], 0)
        self.assertEqual(captured_diagnostics[0]["effectiveDetailCount"], 0)

    def test_ai_input_diagnostics_proves_complete_body_is_in_input_query(self):
        payload = {
            "documentTitle": "经营情况报告",
            "summary": "季度经营情况",
            "bodyText": "综合可控利润27%，利润率400万元。",
            "attachmentTitles": [{"name": "经营明细.xlsx"}],
            "reviewSessionId": "review-test-001",
        }
        query = self.mod.safe_ai_input_text(payload)
        diagnostics = self.mod.build_ai_input_diagnostics(payload, query)
        self.assertEqual(diagnostics["queryField"], "input")
        self.assertTrue(diagnostics["hasFullBodyInQuery"])
        self.assertTrue(diagnostics["hasTitleInQuery"])
        self.assertTrue(diagnostics["hasSummaryInQuery"])
        self.assertTrue(diagnostics["hasUploadedAttachmentsInQuery"])
        self.assertFalse(diagnostics["inputTruncated"])
        self.assertEqual(diagnostics["conversationMode"], "new_request_no_reused_conversation_id")
        self.assertNotIn("queryPreview", diagnostics)

    def test_raw_ai_response_log_contains_only_length_and_hash_metadata(self):
        data = {"output": [{"content": [{"text": "x" * 5000}]}]}
        output = io.StringIO()
        with redirect_stdout(output):
            self.mod.log_raw_ai_response("req-raw-audit", data)
        message = json.loads(output.getvalue())
        self.assertEqual(message["code"], "ai_raw_response")
        self.assertEqual(message["requestId"], "req-raw-audit")
        self.assertTrue(message["rawResponseOmitted"])
        self.assertIn("rawResponseChars", message)
        self.assertIn("rawResponseSha256", message)
        self.assertNotIn("rawResponsePreview", message)
        self.assertNotIn("rawResponse", message)
        self.assertNotIn("x" * 5000, output.getvalue())

    def test_xml_cdata_preserves_cdata_terminator_without_losing_text(self):
        self.assertEqual(
            self.mod.xml_cdata("正文]]>继续"),
            "正文]]]]><![CDATA[>继续",
        )

    def test_extract_attachment_titles_supports_common_shapes(self):
        self.assertEqual(
            self.mod.extract_attachment_titles([
                {"name": "预算明细.xlsx", "url": "https://example.com/1"},
                {"fileName": "审批依据.pdf"},
                {"filename": "预算明细.xlsx"},
            ]),
            ["预算明细.xlsx", "审批依据.pdf"],
        )
        self.assertEqual(
            self.mod.extract_attachment_titles(json.dumps([
                {"title": "会议纪要.docx"},
                {"displayName": "盖章扫描件.pdf"},
            ], ensure_ascii=False)),
            ["会议纪要.docx", "盖章扫描件.pdf"],
        )

    def test_build_ai_input_text_includes_attachment_review_context(self):
        payload = {
            "companyName": "Company",
            "documentType": "请示",
            "documentTitle": "Title",
            "summary": "Summary",
            "bodyText": "正文内容。\n附件：1.预算明细.xlsx\n      2.审批依据.pdf\n\n四川长虹新网科技有限责任公司",
            "attachmentTitles": [{"name": "预算明细.xlsx"}, {"fileName": "采购合同.pdf"}],
        }
        result = self.mod.build_ai_input_text(payload)
        self.assertIn("上传附件标题：", result)
        self.assertIn("1. 预算明细.xlsx", result)
        self.assertIn("2. 采购合同.pdf", result)
        self.assertIn("正文附件清单：", result)
        self.assertIn("2. 审批依据.pdf", result)
        self.assertIn("附件一致性审查要求", result)
        self.assertIn("附件清单/上传附件", result)

    def test_build_ai_input_text_does_not_cap_json_detail_volume(self):
        result = self.mod.build_ai_input_text({
            "documentType": "请示",
            "documentTitle": "综合错误公文",
            "bodyText": "正文同时包含大量不同风险。",
        })

        self.assertNotIn("details最多输出12条", result)
        self.assertIn("优先保留红色风险", result)
        self.assertIn("合并同一问题的重复规则", result)
        self.assertNotIn("details最多输出", result)

    def test_parse_retry_does_not_replace_complete_results_with_eight_item_cap(self):
        result = self.mod.build_ai_parse_retry_input(
            "原始审查要求",
            {
                "errorMessage": "AI返回的JSON疑似被截断",
                "jsonLikelyTruncated": True,
            },
        )

        self.assertNotIn("details最多输出8条", result)
        self.assertNotIn("details最多输出", result)
        self.assertIn("建议处理方式为“可忽略”", result)
        self.assertIn("联网核验失败、未执行或无结果", result)
        self.assertIn("完整", result)

    def test_build_ai_input_text_accepts_direct_attachment_field_value(self):
        payload = {
            "documentType": "通知",
            "documentTitle": "Title",
            "summary": "",
            "bodyText": "请查收。\n附件：附件说明.pdf",
            "attachmentField_m5m5urx9": json.dumps([{"fileName": "附件说明.pdf"}], ensure_ascii=False),
        }
        result = self.mod.build_ai_input_text(payload)
        self.assertIn("附件说明.pdf", result)
        self.assertIn("附件一致性审查要求", result)
        self.assertIn("摘要生成要求", result)
        self.assertIn("documentSummary字段", result)

    def test_apply_attachment_consistency_review_does_not_append_when_matched(self):
        parsed = self.mod.parse_ai_review_text(
            "【审查结论】\n通过\n\n"
            "【风险摘要】\n未发现明显风险。\n\n"
            "【风险统计】\n红色风险：0项\n黄色预警：0项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
        )
        payload = {
            "bodyText": "正文内容。\n附件：1.预算明细\n2.审批依据.pdf",
            "attachmentTitles": [{"name": "预算明细.xlsx"}, {"fileName": "审批依据.pdf"}],
        }
        appended = self.mod.apply_attachment_consistency_review(payload, parsed)
        self.assertFalse(appended)
        self.assertEqual(parsed["yellowCount"], 0)
        self.assertEqual(parsed["details"], [])

    def test_apply_attachment_consistency_review_appends_name_mismatch_detail(self):
        parsed = self.mod.parse_ai_review_text(
            "【审查结论】\n通过\n\n"
            "【风险摘要】\n未发现明显风险。\n\n"
            "【风险统计】\n红色风险：0项\n黄色预警：0项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
        )
        payload = {
            "bodyText": "正文内容。\n附件：1.预算明细.xlsx\n2.审批依据.pdf",
            "attachmentTitles": [{"name": "预算明细.xlsx"}, {"fileName": "采购合同.pdf"}],
        }
        appended = self.mod.apply_attachment_consistency_review(payload, parsed)
        self.assertTrue(appended)
        self.assertEqual(parsed["reviewConclusion"], "待确认")
        self.assertEqual(parsed["yellowCount"], 1)
        self.assertEqual(parsed["aiRiskDetailCount"], 1)
        self.assertEqual(parsed["details"][0]["location"], "附件清单/上传附件")
        self.assertIn("正文列明但未上传：审批依据.pdf", parsed["details"][0]["description"])
        self.assertIn("已上传但正文未列明：采购合同.pdf", parsed["details"][0]["description"])
        self.assertEqual(
            parsed["riskSummary"],
            "共发现1项风险问题，其中红色风险0项、黄色预警1项、蓝色提示0项；"
            "主要问题：正文附件清单与上传附件不一致。",
        )

    def test_apply_attachment_consistency_review_appends_when_uploaded_not_listed(self):
        parsed = self.mod.parse_ai_review_text(
            "【审查结论】\n通过\n\n"
            "【风险摘要】\n无明显风险。\n\n"
            "【风险统计】\n红色风险：0项\n黄色预警：0项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
        )
        payload = {
            "bodyText": "正文内容，没有附件清单。",
            "attachmentTitles": [{"fileName": "会议纪要.pdf"}],
        }
        appended = self.mod.apply_attachment_consistency_review(payload, parsed)
        self.assertTrue(appended)
        self.assertEqual(parsed["details"][0]["issueTitle"], "已上传附件但正文未列明附件")
        self.assertIn("上传附件标题：会议纪要.pdf", parsed["details"][0]["description"])

    def test_apply_attachment_consistency_review_does_not_duplicate_ai_detail(self):
        parsed = {
            "parseSuccess": True,
            "reviewConclusion": "待确认",
            "riskSummary": "附件清单与上传附件不一致。",
            "redCount": 0,
            "yellowCount": 1,
            "blueCount": 0,
            "details": [{
                "issueTitle": "正文附件清单与上传附件不一致",
                "riskLevel": "黄色预警",
                "rule": "附件清单应保持一致",
                "location": "附件清单/上传附件",
                "description": "正文列明但未上传。",
                "suggestion": "请补齐附件。",
                "handleType": "修改后再提交",
            }],
        }
        payload = {
            "bodyText": "正文内容。\n附件：1.审批依据.pdf",
            "attachmentTitles": [{"fileName": "采购合同.pdf"}],
        }
        appended = self.mod.apply_attachment_consistency_review(payload, parsed)
        self.assertFalse(appended)
        self.assertEqual(len(parsed["details"]), 1)

    def test_parse_document_structure_detects_signature_before_attachment(self):
        structure = self.mod.parse_document_structure({
            "documentType": "请示",
            "documentTitle": "关于采购设备的请示",
            "bodyText": (
                "公司领导：\n"
                "现申请采购设备10台。\n"
                "妥否，请批示。\n\n"
                "物资采购部\n"
                "张三\n"
                "2026年7月29日\n\n"
                "附件：1.采购清单.pdf"
            ),
        })

        self.assertEqual(
            structure["signatureCandidates"],
            ["物资采购部", "张三", "2026年7月29日"],
        )
        self.assertEqual(structure["attachmentLines"], ["附件：1.采购清单.pdf"])
        self.assertEqual(structure["lastMainBodySentence"], "妥否，请批示。")
        self.assertNotIn("物资采购部", structure["mainBodyLines"])

    def test_parse_document_structure_detects_signature_after_attachment(self):
        structure = self.mod.parse_document_structure({
            "documentType": "请示",
            "bodyText": (
                "现申请采购设备10台。\n"
                "妥否，请批示。\n\n"
                "附件：1.采购清单.pdf\n\n"
                "物资采购部\n"
                "张三\n"
                "2026年7月29日"
            ),
        })

        self.assertEqual(
            structure["signatureCandidates"],
            ["物资采购部", "张三", "2026年7月29日"],
        )
        self.assertEqual(structure["lastMainBodySentence"], "妥否，请批示。")

    def test_parse_document_structure_does_not_treat_narrative_department_as_signature(self):
        structure = self.mod.parse_document_structure({
            "documentType": "通知",
            "bodyText": (
                "责任部门：物资采购部\n"
                "请物资采购部于2026年8月31日前完成。\n"
                "附件：质量保证函——深圳淇诺科技有限公司"
            ),
        })

        self.assertEqual(structure["signatureCandidates"], [])

    def test_parse_document_structure_does_not_treat_short_heading_as_person_name(self):
        structure = self.mod.parse_document_structure({
            "documentType": "通知",
            "bodyText": "一、工作背景\n采购申请",
        })

        self.assertEqual(structure["signatureCandidates"], [])
        self.assertEqual(structure["mainBodyLines"], ["一、工作背景", "采购申请"])

    def test_f2_body_missing_is_red_and_suppresses_other_hard_rules(self):
        payload = {
            "documentType": "请示",
            "documentTitle": "关于采购设备的请示",
            "bodyText": "附件：1.采购清单.pdf",
        }
        structure = self.mod.parse_document_structure(payload)

        f2_details = self.mod.detect_f2_details(payload, structure)
        f5_details = self.mod.detect_f5_details(payload, structure)

        self.assertEqual([item["_detectorId"] for item in f2_details], ["F2_BODY_MISSING"])
        self.assertEqual(f2_details[0]["riskLevel"], "红色风险")
        self.assertEqual(f2_details[0]["handleType"], "修改后再提交")
        self.assertEqual(f5_details, [])

    def test_f2_duplicate_title_and_signature_are_reported_separately(self):
        payload = {
            "documentType": "请示",
            "documentTitle": "关于采购设备的请示",
            "bodyText": (
                "关于采购设备的请示\n"
                "现申请采购设备10台。\n"
                "妥否，请批示。\n\n"
                "物资采购部\n"
                "张三\n"
                "2026年7月29日\n\n"
                "附件：1.采购清单.pdf"
            ),
        }

        details = self.mod.detect_f2_details(
            payload,
            self.mod.parse_document_structure(payload),
        )

        self.assertEqual(
            [item["_detectorId"] for item in details],
            ["F2_DUPLICATE_TITLE", "F2_MANUAL_SIGNATURE"],
        )
        self.assertTrue(all(item["riskLevel"] == "红色风险" for item in details))

    def test_f5_accepts_only_exact_request_closing(self):
        accepted_payload = {
            "documentType": "请示",
            "bodyText": "现申请采购设备10台。\n妥否，请批示。\n附件：1.采购清单.pdf",
        }
        rejected_values = (
            "以上妥否，请领导批示。",
            "妥否，请批示？",
            "请领导审批！",
            "当否，请批示。",
        )

        accepted = self.mod.detect_f5_details(
            accepted_payload,
            self.mod.parse_document_structure(accepted_payload),
        )
        self.assertEqual(accepted, [])

        for closing in rejected_values:
            with self.subTest(closing=closing):
                payload = {
                    "documentType": "请示",
                    "bodyText": "现申请采购设备10台。\n" + closing,
                }
                details = self.mod.detect_f5_details(
                    payload,
                    self.mod.parse_document_structure(payload),
                )
                self.assertEqual(len(details), 1)
                self.assertEqual(details[0]["_detectorId"], "F5_REQUEST_CLOSING")
                self.assertEqual(details[0]["riskLevel"], "红色风险")

    def test_k6_mes_warehouse_mapping_is_red_and_correct_mappings_pass(self):
        details = self.mod.detect_k6_details({
            "bodyText": "上述设备统一纳入MES（仓储管理系统）进行管理。",
        })

        self.assertEqual(len(details), 1)
        self.assertEqual(details[0]["_detectorId"], "K6_SYSTEM_TERM_MISMATCH")
        self.assertEqual(details[0]["rule"], "K6 企业术语及缩略语规范")
        self.assertEqual(details[0]["riskLevel"], "红色风险")
        self.assertEqual(details[0]["handleType"], "修改后再提交")
        self.assertIn("MES（仓储管理系统）", details[0]["originalSnippet"])

        correct_values = (
            "上述设备统一纳入MES（制造执行系统）进行管理。",
            "上述设备统一纳入WMS（仓储管理系统）进行管理。",
            "MES系统与WMS系统实现数据联动。",
            "仓储管理系统WMS已完成上线。",
        )
        for body_text in correct_values:
            with self.subTest(body_text=body_text):
                self.assertEqual(
                    self.mod.detect_k6_details({"bodyText": body_text}),
                    [],
                )

    def test_k6_hard_rule_replaces_same_w3_yellow_issue(self):
        env_names = (
            "YIDA_HARD_RULES_ENABLED",
            "YIDA_HARD_RULES_SHADOW_MODE",
            "YIDA_HARD_RULE_F2_ENABLED",
            "YIDA_HARD_RULE_F5_ENABLED",
            "YIDA_HARD_RULE_K6_ENABLED",
        )
        old_env = {name: os.environ.get(name) for name in env_names}
        try:
            os.environ["YIDA_HARD_RULES_ENABLED"] = "true"
            os.environ["YIDA_HARD_RULES_SHADOW_MODE"] = "false"
            os.environ["YIDA_HARD_RULE_F2_ENABLED"] = "false"
            os.environ["YIDA_HARD_RULE_F5_ENABLED"] = "false"
            os.environ["YIDA_HARD_RULE_K6_ENABLED"] = "true"
            payload = {
                "documentType": "请示",
                "bodyText": "上述设备统一纳入MES（仓储管理系统）进行管理。",
            }
            parsed = {
                "parseSuccess": True,
                "details": [{
                    "issueTitle": "IT系统术语使用可能混淆",
                    "riskLevel": "黄色预警",
                    "rule": "W3 术语精准度",
                    "location": "正文第二段",
                    "originalSnippet": "MES（仓储管理系统）",
                    "description": (
                        "MES通常指制造执行系统，而仓储管理系统通常缩写为WMS，"
                        "存在概念混用或术语错误风险。"
                    ),
                    "suggestion": "请核对并修正系统缩写与中文名称的对应关系。",
                    "handleType": "人工确认",
                }],
            }

            changed = self.mod.apply_hard_rule_review(payload, parsed)

            self.assertTrue(changed)
            self.assertEqual(len(parsed["details"]), 1)
            self.assertEqual(parsed["details"][0]["rule"], "K6 企业术语及缩略语规范")
            self.assertEqual(parsed["details"][0]["riskLevel"], "红色风险")
            self.assertEqual(parsed["redCount"], 1)
            self.assertEqual(parsed["yellowCount"], 0)
        finally:
            for name, value in old_env.items():
                restore_env(name, value)

    def test_k6_hard_rule_has_independent_child_switch(self):
        old_value = os.environ.get("YIDA_HARD_RULE_K6_ENABLED")
        try:
            payload = {
                "bodyText": "上述设备统一纳入MES（仓储管理系统）进行管理。",
            }
            os.environ["YIDA_HARD_RULE_K6_ENABLED"] = "false"
            self.assertEqual(self.mod.build_hard_rule_details(payload), [])

            os.environ["YIDA_HARD_RULE_K6_ENABLED"] = "true"
            self.assertEqual(
                [
                    item["_detectorId"]
                    for item in self.mod.build_hard_rule_details(payload)
                ],
                ["K6_SYSTEM_TERM_MISMATCH"],
            )
        finally:
            restore_env("YIDA_HARD_RULE_K6_ENABLED", old_value)

    def test_apply_hard_rule_review_replaces_same_ai_issue_and_keeps_distinct_f2(self):
        env_names = (
            "YIDA_HARD_RULES_ENABLED",
            "YIDA_HARD_RULES_SHADOW_MODE",
            "YIDA_HARD_RULE_F2_ENABLED",
            "YIDA_HARD_RULE_F5_ENABLED",
        )
        old_env = {name: os.environ.get(name) for name in env_names}
        try:
            os.environ["YIDA_HARD_RULES_ENABLED"] = "true"
            os.environ["YIDA_HARD_RULES_SHADOW_MODE"] = "false"
            os.environ["YIDA_HARD_RULE_F2_ENABLED"] = "true"
            os.environ["YIDA_HARD_RULE_F5_ENABLED"] = "true"
            payload = {
                "documentType": "请示",
                "documentTitle": "关于采购设备的请示",
                "bodyText": (
                    "关于采购设备的请示\n"
                    "现申请采购设备10台。\n"
                    "以上妥否，请领导批示。\n"
                    "物资采购部"
                ),
            }
            parsed = {
                "parseSuccess": True,
                "details": [
                    {
                        "issueTitle": "正文末尾存在手工落款",
                        "riskLevel": "红色风险",
                        "rule": "F2 要素完整性",
                        "location": "正文落款",
                        "description": "正文末尾重复写入物资采购部落款。",
                        "suggestion": "请删除手工落款。",
                        "handleType": "修改后再提交",
                    },
                    {
                        "issueTitle": "关键时间不明确",
                        "riskLevel": "黄色预警",
                        "rule": "K1 年份及时间节点精准规范",
                        "location": "正文",
                        "description": "任务时间不明确。",
                        "suggestion": "请明确时间。",
                        "handleType": "人工确认",
                    },
                ],
            }

            changed = self.mod.apply_hard_rule_review(payload, parsed)

            self.assertTrue(changed)
            self.assertEqual(len(parsed["details"]), 4)
            self.assertEqual(parsed["redCount"], 3)
            self.assertEqual(parsed["yellowCount"], 1)
            self.assertEqual(parsed["reviewConclusion"], "建议退回修改")
            self.assertEqual(
                {
                    self.mod.hard_rule_issue_family(item)
                    for item in parsed["details"]
                    if self.mod.hard_rule_issue_family(item)
                },
                {
                    "F2_DUPLICATE_TITLE",
                    "F2_MANUAL_SIGNATURE",
                    "F5_REQUEST_CLOSING",
                },
            )
        finally:
            for name, value in old_env.items():
                restore_env(name, value)

    def test_hard_rule_shadow_mode_records_only_redacted_diagnostics(self):
        env_names = (
            "YIDA_HARD_RULES_ENABLED",
            "YIDA_HARD_RULES_SHADOW_MODE",
        )
        old_env = {name: os.environ.get(name) for name in env_names}
        try:
            os.environ["YIDA_HARD_RULES_ENABLED"] = "true"
            os.environ["YIDA_HARD_RULES_SHADOW_MODE"] = "true"
            payload = {
                "documentType": "请示",
                "documentTitle": "关于采购设备的请示",
                "bodyText": "敏感正文内容。\n以上妥否，请领导批示。\n物资采购部",
            }
            parsed = {
                "parseSuccess": True,
                "reviewConclusion": "通过",
                "riskSummary": "无风险",
                "redCount": 0,
                "yellowCount": 0,
                "blueCount": 0,
                "details": [],
            }
            original = json.loads(json.dumps(parsed, ensure_ascii=False))

            changed = self.mod.apply_hard_rule_review(payload, parsed)

            self.assertFalse(changed)
            self.assertEqual(parsed, original)
            diagnostics = payload["_sourceDiagnostics"]["hardRules"]
            self.assertTrue(diagnostics["enabled"])
            self.assertTrue(diagnostics["shadowMode"])
            self.assertEqual(diagnostics["appliedFamilies"], [])
            self.assertIn("F2_MANUAL_SIGNATURE", diagnostics["detectedFamilies"])
            self.assertIn("F5_REQUEST_CLOSING", diagnostics["detectedFamilies"])
            self.assertNotIn(
                "敏感正文内容",
                json.dumps(diagnostics, ensure_ascii=False),
            )
            log_detail = self.mod.review_detail_count_log_detail(parsed, payload)
            self.assertEqual(log_detail["hardRules"], diagnostics)
        finally:
            for name, value in old_env.items():
                restore_env(name, value)

    def test_deterministic_reviews_are_idempotent_with_attachment_rule(self):
        env_names = (
            "YIDA_HARD_RULES_ENABLED",
            "YIDA_HARD_RULES_SHADOW_MODE",
        )
        old_env = {name: os.environ.get(name) for name in env_names}
        try:
            os.environ["YIDA_HARD_RULES_ENABLED"] = "true"
            os.environ["YIDA_HARD_RULES_SHADOW_MODE"] = "false"
            payload = {
                "documentType": "请示",
                "bodyText": "现申请采购设备。\n请领导审批！\n附件：1.采购清单.pdf",
                "attachmentTitles": [{"fileName": "报价文件.pdf"}],
            }
            parsed = {"parseSuccess": True, "details": []}

            first_changed = self.mod.apply_deterministic_reviews(payload, parsed)
            first_details = json.loads(json.dumps(parsed["details"], ensure_ascii=False))
            second_changed = self.mod.apply_deterministic_reviews(payload, parsed)

            self.assertTrue(first_changed)
            self.assertFalse(second_changed)
            self.assertEqual(parsed["details"], first_details)
            self.assertEqual(len(parsed["details"]), 2)
        finally:
            for name, value in old_env.items():
                restore_env(name, value)

    def test_hard_rule_global_switch_and_child_switches_are_independent(self):
        env_names = (
            "YIDA_HARD_RULES_ENABLED",
            "YIDA_HARD_RULES_SHADOW_MODE",
            "YIDA_HARD_RULE_F2_ENABLED",
            "YIDA_HARD_RULE_F5_ENABLED",
        )
        old_env = {name: os.environ.get(name) for name in env_names}
        try:
            payload = {
                "documentType": "请示",
                "bodyText": "现申请采购设备。\n请领导审批！\n物资采购部",
            }
            parsed = {"parseSuccess": True, "details": []}

            os.environ["YIDA_HARD_RULES_ENABLED"] = "false"
            os.environ["YIDA_HARD_RULES_SHADOW_MODE"] = "false"
            self.assertFalse(self.mod.apply_hard_rule_review(payload, parsed))
            self.assertEqual(parsed["details"], [])

            os.environ["YIDA_HARD_RULES_ENABLED"] = "true"
            os.environ["YIDA_HARD_RULE_F2_ENABLED"] = "false"
            os.environ["YIDA_HARD_RULE_F5_ENABLED"] = "true"
            f5_only = self.mod.build_hard_rule_details(payload)
            self.assertEqual(
                [item["_detectorId"] for item in f5_only],
                ["F5_REQUEST_CLOSING"],
            )

            os.environ["YIDA_HARD_RULE_F2_ENABLED"] = "true"
            os.environ["YIDA_HARD_RULE_F5_ENABLED"] = "false"
            f2_only = self.mod.build_hard_rule_details(payload)
            self.assertEqual(
                [item["_detectorId"] for item in f2_only],
                ["F2_MANUAL_SIGNATURE"],
            )
        finally:
            for name, value in old_env.items():
                restore_env(name, value)

    def test_rule_catalog_warn_keeps_unknown_and_strict_drops_it(self):
        old_mode = os.environ.get("YIDA_RULE_CATALOG_ENFORCEMENT")
        try:
            details = [
                {
                    "issueTitle": "已知规则",
                    "riskLevel": "红色风险",
                    "rule": "F2 要素完整性",
                    "description": "已知规则问题。",
                },
                {
                    "issueTitle": "未知规则",
                    "riskLevel": "黄色预警",
                    "rule": "F99 未登记规则",
                    "description": "未知规则问题。",
                },
            ]

            os.environ["YIDA_RULE_CATALOG_ENFORCEMENT"] = "warn"
            warn_payload = {}
            warn_parsed = {"details": json.loads(json.dumps(details, ensure_ascii=False))}
            self.mod.record_rule_catalog_diagnostics(warn_payload, warn_parsed)
            self.assertEqual(len(warn_parsed["details"]), 2)
            self.assertEqual(
                warn_payload["_sourceDiagnostics"]["ruleCatalog"]["unknownRuleIds"],
                ["F99"],
            )

            os.environ["YIDA_RULE_CATALOG_ENFORCEMENT"] = "strict"
            strict_payload = {}
            strict_parsed = {"details": json.loads(json.dumps(details, ensure_ascii=False))}
            self.mod.record_rule_catalog_diagnostics(strict_payload, strict_parsed)
            self.assertEqual(len(strict_parsed["details"]), 1)
            self.assertEqual(strict_parsed["details"][0]["rule"], "F2 要素完整性")
            self.assertEqual(strict_parsed["redCount"], 1)
            self.assertEqual(strict_parsed["yellowCount"], 0)

            os.environ["YIDA_RULE_CATALOG_ENFORCEMENT"] = "off"
            off_payload = {}
            off_parsed = {"details": json.loads(json.dumps(details, ensure_ascii=False))}
            self.mod.record_rule_catalog_diagnostics(off_payload, off_parsed)
            self.assertEqual(len(off_parsed["details"]), 2)
            self.assertEqual(
                off_payload["_sourceDiagnostics"]["ruleCatalog"]["unknownRuleIds"],
                [],
            )
        finally:
            restore_env("YIDA_RULE_CATALOG_ENFORCEMENT", old_mode)

    def test_safe_ai_input_text_limits_long_format_source(self):
        payload = {
            "companyName": "Company",
            "documentType": "Request",
            "documentTitle": "Title",
            "summary": "Summary",
            "bodyText": "Plain body " * 6000,
            "bodyHtml": "<p>" + ("x" * 20000) + "</p>",
        }
        result = self.mod.safe_ai_input_text(payload)
        self.assertLessEqual(len(result), self.mod.DEAP_AI_MAX_INPUT_CHARS)
        self.assertIn("AI input truncated", result)
        self.assertIn("Plain body", result)

    def test_limit_ai_input_text_limits_chars(self):
        result = self.mod.limit_ai_input_text("正文" * 4000, 3500)
        self.assertLessEqual(len(result), 3500)
        self.assertIn("AI input truncated", result)

    def test_trial_review_record_writes_detail_table(self):
        captured = {}
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")

        def fake_yida_post(app_type, path, params):
            captured["appType"] = app_type
            captured["path"] = path
            captured["params"] = params
            return {"success": True, "result": "FINST-DETAIL-001"}

        def fake_http_request(method, url, headers=None, json_body=None, **kwargs):
            captured["method"] = method
            captured["url"] = url
            captured["headers"] = headers
            captured["json_body"] = json_body
            captured["params"] = {
                "formDataJson": json_body["formDataJsonList"][0],
            }
            return FakeResponse(200, {"success": True, "result": ["FINST-DETAIL-001"]})

        os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
        os.environ["YIDA_USER_ID"] = "user001"
        self.mod.get_dingtalk_access_token = lambda: "token"
        self.mod.http_request = fake_http_request
        self.mod.yida_post = fake_yida_post
        payload = {
            "mode": "trial",
            "requestId": "trial-detail-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "documentType": "请示",
            "documentTitle": "测试明细回写",
            "summary": "测试",
            "triggerUserId": "user001",
            "initiatorUserId": "user001",
            "initiatorDeptName": "中国区经营中心-客户管理处",
        }
        parsed = {
            "reviewConclusion": "建议退回修改",
            "riskSummary": "存在风险",
            "redCount": 1,
            "yellowCount": 0,
            "blueCount": 0,
            "details": [
                {
                    "issueTitle": "缺少依据",
                    "riskLevel": "红色风险",
                    "rule": "请示事项应说明依据",
                    "location": "正文",
                    "description": "未说明依据",
                    "suggestion": "补充依据",
                    "handleType": "修改后再提交",
                }
            ],
        }
        record_id = self.mod.create_review_record(payload, parsed, 1719705600000, "审查完成", 1)
        fields = self.mod.REVIEW_RECORD_FIELDS
        form_data = json.loads(captured["params"]["formDataJson"])
        rows = form_data[fields["detailTable"]]
        self.assertEqual(record_id, "FINST-DETAIL-001")
        self.assertEqual(form_data[fields["reviewer"]], ["user001"])
        self.assertEqual(form_data[fields["initiatorDepartment"]], "中国区经营中心")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][fields["detailIssueTitle"]], "缺少依据")
        self.assertEqual(rows[0][fields["detailRiskLevel"]], "🔴 红色风险")
        self.assertEqual(rows[0][fields["detailHandleType"]], "修改后再提交")

        self.assertIn("/v1.0/yida/forms/instances/batchSave", captured["url"])
        self.assertEqual(captured["headers"]["x-acs-dingtalk-access-token"], "token")
        restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
        restore_env("YIDA_USER_ID", old_user_id)

    def test_create_review_record_uses_source_initiator_as_record_creator(self):
        captured = {}

        def fake_batch_save(payload, form_uuid, form_data_list, action):
            captured["payload"] = payload
            captured["formUuid"] = form_uuid
            captured["rows"] = form_data_list
            captured["action"] = action
            return {"result": ["FINST-CREATOR-001"]}

        self.mod.dingtalk_yida_batch_save_form_instances = fake_batch_save
        payload = {
            "mode": "formal",
            "requestId": "formal-record-creator-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SOURCE-001",
            "documentType": "请示",
            "documentTitle": "测试记录创建人",
            "initiatorUserId": "source-drafter-001",
            "initiatorDeptName": "研发部",
            "triggerUserId": "connector-user-001",
            "writeUserId": "system-writer-001",
        }
        parsed = {
            "reviewConclusion": "通过",
            "riskSummary": "未发现风险",
            "redCount": 0,
            "yellowCount": 0,
            "blueCount": 0,
            "details": [],
        }

        record_id = self.mod.create_review_record(payload, parsed, 1719705600000, "审查完成", 1)

        self.assertEqual(record_id, "FINST-CREATOR-001")
        self.assertEqual(captured["payload"]["writeUserId"], "source-drafter-001")
        self.assertEqual(captured["payload"]["triggerUserId"], "connector-user-001")
        self.assertEqual(captured["action"], "createReviewRecord")

    def test_create_review_record_merges_decision_item_fields_when_configured(self):
        env_names = [
            "REVIEW_RECORD_DECISION_ITEMS_FIELD_ID",
            "REVIEW_RECORD_DECISION_CONFIDENCE_FIELD_ID",
            "REVIEW_RECORD_DECISION_BASIS_FIELD_ID",
            "REVIEW_RECORD_DECISION_NEED_MANUAL_FIELD_ID",
            "REVIEW_RECORD_DECISION_SUMMARY_FIELD_ID",
            "REVIEW_RECORD_DECISION_LEVEL_FIELD_ID",
        ]
        old_env = {name: os.environ.get(name) for name in env_names}
        captured = {}

        def fake_batch_save(payload, form_uuid, rows, action):
            captured["form_uuid"] = form_uuid
            captured["rows"] = rows
            return {"success": True, "result": ["FINST-RECORD-DECISION"]}

        try:
            os.environ["REVIEW_RECORD_DECISION_ITEMS_FIELD_ID"] = "multiSelect_decision_items"
            os.environ["REVIEW_RECORD_DECISION_CONFIDENCE_FIELD_ID"] = "textarea_decision_confidence"
            os.environ["REVIEW_RECORD_DECISION_BASIS_FIELD_ID"] = "textarea_decision_basis"
            os.environ["REVIEW_RECORD_DECISION_NEED_MANUAL_FIELD_ID"] = "select_decision_manual"
            os.environ["REVIEW_RECORD_DECISION_SUMMARY_FIELD_ID"] = "textarea_decision_summary"
            os.environ["REVIEW_RECORD_DECISION_LEVEL_FIELD_ID"] = "select_decision_level"
            self.mod.dingtalk_yida_batch_save_form_instances = fake_batch_save
            payload = {
                "mode": "formal",
                "requestId": "formal-record-decision-001",
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-SOURCE-DECISION",
                "documentType": "请示",
                "documentTitle": "测试决策事项记录",
                "_decisionItemResult": {
                    "success": True,
                    "enabled": True,
                    "callSuccess": True,
                    "parseSuccess": True,
                    "decisionItems": [
                        {"item": "数智化转型", "confidence": 0.88, "basis": "涉及系统建设"},
                        {"item": "合规与风控", "confidence": 0.72, "basis": "涉及合规审查"},
                    ],
                    "categoryNames": ["数智化转型", "合规与风控"],
                    "primaryCategory": "数智化转型",
                    "decisionLevel": "核心决策",
                    "decisionLevelReason": "涉及公司级系统能力建设",
                    "businessSubstance": "建设公文智能审查能力",
                    "financeLabelAllowed": False,
                    "financeLabelReason": "不属于资金安排决策",
                    "manualReviewRequired": True,
                    "manualReviewReason": "需确认系统影响范围",
                    "summary": "涉及数智化与合规事项",
                },
            }
            parsed = {
                "reviewConclusion": "通过",
                "riskSummary": "未发现明显风险。",
                "redCount": 0,
                "yellowCount": 0,
                "blueCount": 0,
                "details": [],
            }
            record_id = self.mod.create_review_record(payload, parsed, 1719705600000, "审查完成", 1)
            form_data = captured["rows"][0]
            self.assertEqual(record_id, "FINST-RECORD-DECISION")
            self.assertEqual(form_data["multiSelect_decision_items"], ["数智化转型", "合规与风控"])
            self.assertEqual(form_data["select_decision_level"], "核心决策")
            self.assertIn("数智化转型: 0.88", form_data["textarea_decision_confidence"])
            self.assertIn("合规与风控: 涉及合规审查", form_data["textarea_decision_basis"])
            self.assertEqual(form_data["select_decision_manual"], "是")
            self.assertIn("建设公文智能审查能力", form_data["textarea_decision_summary"])
            self.assertIn("事项决策级别：核心决策", form_data["textarea_decision_summary"])
            self.assertNotIn("decisionItems", json.dumps(form_data, ensure_ascii=False))
        finally:
            for name, value in old_env.items():
                restore_env(name, value)

    def test_update_source_record_uses_official_form_instance_api(self):
        captured = {}
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "user001"
            self.mod.get_dingtalk_access_token = lambda: "token"
            self.mod.yida_post = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("legacy yida_post must not be called"))

            def fake_http_request(method, url, headers=None, json_body=None, **kwargs):
                captured["method"] = method
                captured["url"] = url
                captured["headers"] = headers
                captured["json_body"] = json_body
                return FakeResponse(200, {"success": True})

            self.mod.http_request = fake_http_request
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-SOURCE-001",
                "triggerUserId": "user001",
            }
            fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
            self.mod.update_source_record(payload, {fields["status"]: "审查完成"})
            self.assertEqual(captured["method"], "PUT")
            self.assertIn("/v2.0/yida/forms/instances", captured["url"])
            self.assertEqual(captured["headers"]["x-acs-dingtalk-access-token"], "token")
            self.assertEqual(captured["json_body"]["formInstanceId"], "FINST-SOURCE-001")
            self.assertEqual(captured["json_body"]["formUuid"], self.mod.REQUEST_FORM_UUID)
            self.assertIs(captured["json_body"]["useLatestVersion"], True)
            self.assertIs(captured["json_body"]["useAlias"], False)
            self.assertNotIn("formInstanceIdList", captured["json_body"])
            self.assertNotIn("ignoreEmpty", captured["json_body"])
            self.assertEqual(json.loads(captured["json_body"]["updateFormDataJson"])[fields["status"]], "审查完成")
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)

    def test_update_source_record_sends_empty_value_for_reset(self):
        captured = {}
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "user001"
            self.mod.get_dingtalk_access_token = lambda: "token"

            def fake_http_request(method, url, headers=None, json_body=None, **kwargs):
                captured["json_body"] = json_body
                return FakeResponse(200, {"success": True})

            self.mod.http_request = fake_http_request
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-SOURCE-RESET-001",
                "triggerUserId": "user001",
            }
            fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
            self.mod.update_source_record(payload, {fields["conclusion"]: ""}, ignore_empty=False)
            self.assertNotIn("ignoreEmpty", captured["json_body"])
            self.assertEqual(json.loads(captured["json_body"]["updateFormDataJson"])[fields["conclusion"]], "")
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)

    def test_update_source_record_uses_official_subtable_api_for_detail_table(self):
        captured = []
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "user001"
            self.mod.get_dingtalk_access_token = lambda: "token"

            def fake_http_request(method, url, headers=None, json_body=None, **kwargs):
                captured.append({"method": method, "url": url, "json_body": json_body})
                return FakeResponse(200, {"success": True})

            self.mod.http_request = fake_http_request
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-SOURCE-SUBTABLE-001",
                "triggerUserId": "user001",
            }
            fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
            rows = [{"rowId": "ROW-001", fields["detailIssueTitle"]: "Issue"}]
            self.mod.update_source_record(payload, {
                fields["status"]: "审查完成",
                fields["detailTable"]: rows,
            })
            self.assertEqual(len(captured), 2)
            main_call = captured[0]
            subtable_call = captured[1]
            self.assertEqual(main_call["method"], "PUT")
            self.assertIn("/v2.0/yida/forms/instances", main_call["url"])
            self.assertNotIn(fields["detailTable"], json.loads(main_call["json_body"]["updateFormDataJson"]))
            self.assertEqual(subtable_call["method"], "POST")
            self.assertIn("/v2.0/yida/forms/updateSubTable", subtable_call["url"])
            self.assertEqual(subtable_call["json_body"]["formInstanceId"], "FINST-SOURCE-SUBTABLE-001")
            self.assertEqual(subtable_call["json_body"]["tableFieldIds"], fields["detailTable"])
            self.assertEqual(json.loads(subtable_call["json_body"]["updateFormDataJson"])[fields["detailTable"]], rows)
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)

    def test_update_formal_success_writes_ai_area_with_latest_details_without_user_fields(self):
        calls = []

        def fake_update_source_record(payload, form_data):
            calls.append(form_data)

        self.mod.update_source_record = fake_update_source_record
        payload = {
            "mode": "formal",
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SOURCE-001",
            "documentType": "请示",
        }
        parsed = {
            "reviewConclusion": "待确认",
            "riskSummary": "存在一项需人工复核的问题。",
            "redCount": 0,
            "yellowCount": 1,
            "blueCount": 0,
            "details": [
                {
                    "issueTitle": "请示文件内容缺失",
                    "riskLevel": "黄色预警",
                    "rule": "F2 要素完整性",
                    "location": "全文",
                    "description": "用户未提供公文正文。",
                    "suggestion": "补充完整正文后重新提交。",
                    "handleType": "人工确认",
                }
            ],
        }
        warning = self.mod.update_formal_success(payload, parsed, "REC-001", 1719705600000, 2, 1)
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        source_fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]
        self.assertEqual(warning, "")
        self.assertEqual(len(calls), 1)
        latest_form_data = calls[0]
        self.assertEqual(latest_form_data[fields["status"]], "审查完成")
        self.assertEqual(latest_form_data[fields["reviewCount"]], 2)
        self.assertEqual(len(latest_form_data[fields["detailTable"]]), 1)
        self.assertEqual(latest_form_data[fields["detailTable"]][0][fields["detailIssueTitle"]], "请示文件内容缺失")
        self.assertEqual(latest_form_data[fields["detailTable"]][0][fields["detailRiskLevel"]], "⚠️ 黄色预警")
        self.assertNotIn(source_fields["documentTitle"], latest_form_data)
        self.assertNotIn(source_fields["summary"], latest_form_data)
        self.assertNotIn(source_fields["bodyRichText"], latest_form_data)

    def test_update_formal_success_merges_primary_decision_item_into_single_final_payload(self):
        calls = []

        def fake_update_source_record(payload, form_data):
            calls.append(form_data)

        self.mod.update_source_record = fake_update_source_record
        payload = {
            "mode": "formal",
            "requestId": "formal-decision-writeback-001",
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SOURCE-DECISION-001",
            "documentType": "请示",
            "decisionLevelFieldId": "select_decision_level",
            "_decisionItemResult": {
                "success": True,
                "enabled": True,
                "callSuccess": True,
                "parseSuccess": True,
                "decisionItems": [
                    {"item": "数智化转型", "confidence": 0.88, "basis": "涉及系统建设"},
                    {"item": "合规与风控", "confidence": 0.72, "basis": "涉及合规审查"},
                ],
                "categoryNames": ["数智化转型", "合规与风控"],
                "primaryCategory": "数智化转型",
                "decisionLevel": "核心决策",
                "manualReviewRequired": False,
                "summary": "涉及数智化与合规事项",
            },
        }
        parsed = {
            "reviewConclusion": "通过",
            "riskSummary": "未发现明显风险。",
            "redCount": 0,
            "yellowCount": 0,
            "blueCount": 0,
            "details": [],
        }
        self.mod.update_formal_success(payload, parsed, "REC-DECISION", 1719705600000, 1, 0)
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        self.assertEqual(len(calls), 1)
        latest_form_data = calls[0]
        self.assertEqual(latest_form_data[fields["decisionItems"]], "数智化转型")
        self.assertIsInstance(latest_form_data[fields["decisionItems"]], str)
        self.assertEqual(latest_form_data["select_decision_level"], "核心决策")
        self.assertEqual(latest_form_data[fields["recordId"]], "REC-DECISION")

    def test_update_formal_success_writes_ai_generated_summary_when_empty(self):
        calls = []

        def fake_update_source_record(payload, form_data):
            calls.append(form_data)

        self.mod.update_source_record = fake_update_source_record
        payload = {
            "mode": "formal",
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SOURCE-SUMMARY-001",
            "documentType": "请示",
            "summary": "申请采购测试设备。",
            "_summaryGeneratedByAi": True,
        }
        parsed = {
            "reviewConclusion": "通过",
            "documentSummary": "申请采购测试设备。",
            "riskSummary": "未发现明显风险。",
            "redCount": 0,
            "yellowCount": 0,
            "blueCount": 0,
            "details": [],
        }
        self.mod.update_formal_success(payload, parsed, "REC-SUMMARY", 1719705600000, 1, 0)
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        source_fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]
        latest_form_data = calls[0]
        self.assertEqual(latest_form_data[fields["status"]], "审查完成")
        self.assertEqual(latest_form_data[source_fields["summary"]], "申请采购测试设备。")

    def test_apply_generated_document_summary_does_not_overwrite_existing_summary(self):
        payload = {"summary": "人工填写摘要"}
        parsed = {"documentSummary": "AI生成摘要"}
        self.mod.apply_generated_document_summary(payload, parsed)
        self.assertEqual(payload["summary"], "人工填写摘要")
        self.assertNotIn("_summaryGeneratedByAi", payload)

    def test_update_formal_success_writes_formatted_risk_stats_text_when_configured(self):
        calls = []
        old_field = os.environ.get("YIDA_REQUEST_RISK_STATS_FIELD_ID")

        def fake_update_source_record(payload, form_data):
            calls.append(form_data)

        self.mod.update_source_record = fake_update_source_record
        try:
            os.environ["YIDA_REQUEST_RISK_STATS_FIELD_ID"] = "textareaField_risk_stats"
            payload = {
                "mode": "formal",
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-SOURCE-RISK-STATS",
                "documentType": "请示",
            }
            parsed = {
                "reviewConclusion": "待确认",
                "riskSummary": "存在多类风险。",
                "redCount": 1,
                "yellowCount": 2,
                "blueCount": 3,
                "details": [
                    {"issueTitle": "红色问题", "riskLevel": "red", "description": "Desc"},
                ],
            }

            self.mod.update_formal_success(payload, parsed, "REC-STATS", 1719705600000, 1, 0)

            self.assertEqual(
                calls[0]["textareaField_risk_stats"],
                "【风险统计】\n🔴 红色风险：1项\n⚠️ 黄色预警：2项\nℹ️ 蓝色提示：3项",
            )
            self.assertNotIn("<", calls[0]["textareaField_risk_stats"])
        finally:
            restore_env("YIDA_REQUEST_RISK_STATS_FIELD_ID", old_field)

    def test_update_formal_success_sends_only_latest_review_rows_on_repeat(self):
        calls = []

        def fake_update_source_record(payload, form_data):
            calls.append(form_data)

        self.mod.update_source_record = fake_update_source_record
        payload = {
            "mode": "formal",
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SOURCE-001",
            "documentType": "请示",
            "_sourceAiWritebackState": {
                "conclusion": "建议退回修改",
                "riskSummary": "上一轮摘要",
                "recordId": "REC-OLD",
                "detailTable": [{"old": "row"}],
            },
            "_sourceAiDetailRows": [
                {
                    "rowId": "ROW-OLD-001",
                    "id": "ID-OLD-001",
                    "textField_unrelated": "should not be copied",
                }
            ],
        }
        parsed = {
            "reviewConclusion": "待确认",
            "riskSummary": "本轮最新摘要。",
            "redCount": 0,
            "yellowCount": 1,
            "blueCount": 0,
            "details": [
                {
                    "issueTitle": "本轮最新问题",
                    "riskLevel": "黄色预警",
                    "description": "本轮说明。",
                }
            ],
        }
        self.mod.update_formal_success(payload, parsed, "REC-002", 1719705600000, 2, 1)
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        self.assertEqual(len(calls), 1)
        latest_rows = calls[0][fields["detailTable"]]
        self.assertEqual(len(latest_rows), 1)
        self.assertEqual(latest_rows[0][fields["detailIssueTitle"]], "本轮最新问题")
        self.assertEqual(latest_rows[0]["rowId"], "ROW-OLD-001")
        self.assertEqual(latest_rows[0]["id"], "ID-OLD-001")
        self.assertNotIn("上一轮摘要", json.dumps(calls[0], ensure_ascii=False))
        self.assertNotIn("textField_unrelated", latest_rows[0])

    def test_normalize_review_details_ignores_identity_only_rows(self):
        details = [
            {"rowId": "ROW-001", "id": "ID-001", "uuid": "UUID-001", "_id": "INNER-ID"},
            {"rowId": "ROW-002", "issueTitle": "   ", "description": ""},
            {"rowId": "ROW-003", "title": "Valid title"},
            {"rowId": "ROW-004", "riskLevel": "yellow"},
        ]
        normalized = self.mod.normalizeReviewDetails(details)
        self.assertEqual(len(normalized), 2)
        self.assertEqual(normalized[0]["title"], "Valid title")
        self.assertEqual(normalized[1]["riskLevel"], "yellow")

    def test_review_detail_business_content_uses_only_business_fields(self):
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        identity_only = {
            "rowId": "ROW-001",
            "id": "ID-001",
            "{}_id".format(fields["detailRiskLevel"]): "option-yellow",
        }
        valid = {
            "rowId": "ROW-002",
            fields["detailDescription"]: "Has business content",
        }
        self.assertFalse(self.mod.review_detail_has_business_content(identity_only, fields))
        self.assertTrue(self.mod.review_detail_has_business_content(valid, fields))

    def test_update_formal_success_writes_empty_detail_array_and_zero_count(self):
        calls = []
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        old_count_field = fields.get("aiRiskDetailCount")
        fields["aiRiskDetailCount"] = "numberField_ai_detail_count"

        def fake_update_source_record(payload, form_data):
            calls.append(form_data)

        self.mod.update_source_record = fake_update_source_record
        try:
            payload = {
                "mode": "formal",
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-SOURCE-EMPTY-DETAIL",
                "documentType": "璇风ず",
                "_sourceAiDetailRows": [{"rowId": "ROW-OLD", fields["detailIssueTitle"]: "Old issue"}],
            }
            parsed = {
                "reviewConclusion": "閫氳繃",
                "riskSummary": "No risk",
                "redCount": 0,
                "yellowCount": 0,
                "blueCount": 0,
                "details": [{"rowId": "ROW-EMPTY", "id": "ID-EMPTY"}],
            }
            self.mod.update_formal_success(payload, parsed, "REC-EMPTY", 1719705600000, 2, 0)
            self.assertEqual(calls[0][fields["detailTable"]], [])
            self.assertEqual(calls[0][fields["aiRiskDetailCount"]], 0)
            self.assertEqual(parsed["normalizedReviewDetailsCount"], 0)
            self.assertTrue(parsed["subTableHiddenWhenEmpty"])
        finally:
            if old_count_field is None:
                fields.pop("aiRiskDetailCount", None)
            else:
                fields["aiRiskDetailCount"] = old_count_field

    def test_update_formal_success_writes_valid_detail_count(self):
        calls = []
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        old_count_field = fields.get("aiRiskDetailCount")
        fields["aiRiskDetailCount"] = "numberField_ai_detail_count"

        def fake_update_source_record(payload, form_data):
            calls.append(form_data)

        self.mod.update_source_record = fake_update_source_record
        try:
            payload = {
                "mode": "formal",
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-SOURCE-VALID-DETAIL",
                "documentType": "璇风ず",
            }
            parsed = {
                "reviewConclusion": "manual",
                "riskSummary": "One issue",
                "redCount": 0,
                "yellowCount": 1,
                "blueCount": 0,
                "details": [
                    {"rowId": "ROW-EMPTY", "id": "ID-EMPTY"},
                    {"issueTitle": "Issue", "riskLevel": "榛勮壊棰勮", "description": "Desc"},
                ],
            }
            self.mod.update_formal_success(payload, parsed, "REC-VALID", 1719705600000, 2, 0)
            self.assertEqual(len(calls[0][fields["detailTable"]]), 1)
            self.assertEqual(calls[0][fields["aiRiskDetailCount"]], 1)
            self.assertEqual(parsed["aiRiskDetailCount"], 1)
            self.assertFalse(parsed["subTableHiddenWhenEmpty"])
        finally:
            if old_count_field is None:
                fields.pop("aiRiskDetailCount", None)
            else:
                fields["aiRiskDetailCount"] = old_count_field

    def test_request_flow_diagnostics_field_id_can_be_configured_by_env(self):
        old_field = os.environ.get("YIDA_REQUEST_FLOW_DIAGNOSTICS_FIELD_ID")
        try:
            os.environ["YIDA_REQUEST_FLOW_DIAGNOSTICS_FIELD_ID"] = "textareaField_flowdiag001"
            fields = self.mod.get_form_config({
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            })
            self.assertEqual(fields["flowDiagnostics"], "textareaField_flowdiag001")
        finally:
            restore_env("YIDA_REQUEST_FLOW_DIAGNOSTICS_FIELD_ID", old_field)

    def test_request_flow_diagnostics_field_id_defaults_to_mapped_field(self):
        old_field = os.environ.get("YIDA_REQUEST_FLOW_DIAGNOSTICS_FIELD_ID")
        try:
            os.environ.pop("YIDA_REQUEST_FLOW_DIAGNOSTICS_FIELD_ID", None)
            fields = self.mod.get_form_config({
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            })
            self.assertEqual(fields["flowDiagnostics"], "textareaField_mpzcscry")
        finally:
            restore_env("YIDA_REQUEST_FLOW_DIAGNOSTICS_FIELD_ID", old_field)

    def test_source_diagnostics_persist_only_review_metadata(self):
        old_assistant_id = os.environ.get("DEAP_AI_ASSISTANT_ID")
        try:
            os.environ["DEAP_AI_ASSISTANT_ID"] = "assistant-secret-1234"
            payload = {
                "requestId": "formal-diagnostics-001",
                "bodyText": "full body must never be persisted",
            }
            input_text = "prompt\nfull body must never be persisted"
            self.mod.initialize_source_diagnostics(payload, input_text)
            self.mod.record_source_diagnostics_response(payload, "model response text")
            self.mod.record_source_diagnostics_parse(payload, {
                "parseSuccess": True,
                "parseProtocol": "json-v1",
                "modelDeclaredRiskCounts": {"red": 1, "yellow": 2, "blue": 3},
                "rawReviewDetailsCount": 4,
                "normalizedReviewDetailsCount": 1,
                "droppedReviewDetailsCount": 3,
                "defaultedDetailFieldCount": 5,
                "droppedDetailReasons": {
                    "missingDescription": 1,
                    "nonObject": 2,
                },
                "modelStatsConflict": True,
                "details": [{"issueTitle": "Issue"}],
            })
            self.mod.record_source_diagnostics_writeback(payload, 1)

            diagnostics = payload["_sourceDiagnostics"]
            serialized = json.dumps(diagnostics, ensure_ascii=False)
            self.assertEqual(diagnostics["requestId"], "formal-diagnostics-001")
            self.assertEqual(diagnostics["codeVersion"], self.mod.CODE_VERSION)
            self.assertEqual(diagnostics["input"]["inputChars"], len(input_text))
            self.assertTrue(diagnostics["input"]["bodyIncludedInInput"])
            self.assertEqual(diagnostics["modelResponse"]["chars"], len("model response text"))
            self.assertEqual(diagnostics["modelDeclaredRiskCounts"], {"red": 1, "yellow": 2, "blue": 3})
            self.assertEqual(diagnostics["parseProtocol"], "json-v1")
            self.assertEqual(diagnostics["rawDetailCount"], 4)
            self.assertEqual(diagnostics["effectiveDetailCount"], 1)
            self.assertEqual(diagnostics["droppedDetailCount"], 3)
            self.assertEqual(diagnostics["defaultedDetailFieldCount"], 5)
            self.assertEqual(
                diagnostics["droppedDetailReasons"],
                {"missingDescription": 1, "nonObject": 2},
            )
            self.assertTrue(diagnostics["modelStatsConflict"])
            self.assertEqual(diagnostics["parsedDetailCount"], 1)
            self.assertEqual(diagnostics["writtenDetailCount"], 1)
            self.assertNotIn("full body must never be persisted", serialized)
            self.assertNotIn("model response text", serialized)
        finally:
            restore_env("DEAP_AI_ASSISTANT_ID", old_assistant_id)

    def test_notice_flow_diagnostics_field_id_can_be_configured_by_env(self):
        old_field = os.environ.get("YIDA_NOTICE_FLOW_DIAGNOSTICS_FIELD_ID")
        try:
            os.environ["YIDA_NOTICE_FLOW_DIAGNOSTICS_FIELD_ID"] = "textareaField_notice_diag001"
            fields = self.mod.get_form_config({
                "sourceFormUuid": self.mod.NOTICE_FORM_UUID,
            })
            self.assertEqual(fields["flowDiagnostics"], "textareaField_notice_diag001")
        finally:
            restore_env("YIDA_NOTICE_FLOW_DIAGNOSTICS_FIELD_ID", old_field)

    def test_target_official_forms_have_source_and_writeback_mappings(self):
        expected = {
            self.mod.REPORT_FORM_UUID: {
                "sourceForm": "报告-新网科技",
                "bodyRichText": "editorField_m553lkky",
                "decisionLevel": "selectField_in2l12vnv",
                "status": "selectField_in2n22gex",
            },
            self.mod.BRIEFING_FORM_UUID: {
                "sourceForm": "通报-新网科技",
                "bodyRichText": "editorField_md2gin32",
                "decisionLevel": "selectField_j32311289",
                "status": "selectField_j3232z1kd",
            },
            self.mod.MEETING_MINUTES_FORM_UUID: {
                "sourceForm": "会议纪要-新网科技",
                "bodyRichText": "editorField_m553lkky",
                "decisionLevel": "selectField_kh161xnlg",
                "status": "selectField_kh1623k25",
            },
        }
        for form_uuid, fields in expected.items():
            with self.subTest(formUuid=form_uuid):
                source_fields = self.mod.FORM_SOURCE_FIELDS[form_uuid]
                write_fields = self.mod.get_form_config({"sourceFormUuid": form_uuid})
                self.assertEqual(source_fields["bodyRichText"], fields["bodyRichText"])
                self.assertEqual(write_fields["sourceForm"], fields["sourceForm"])
                self.assertEqual(write_fields["decisionItems"], self.mod.DECISION_ITEM_SOURCE_FIELD_DEFAULT)
                self.assertEqual(write_fields["decisionLevel"], fields["decisionLevel"])
                self.assertEqual(write_fields["status"], fields["status"])
                self.assertIn("detailOriginalSnippet", write_fields)

    def test_document_type_resolves_target_official_form_configs(self):
        cases = [
            ("报告", self.mod.REPORT_FORM_UUID, "报告-新网科技"),
            ("通报", self.mod.BRIEFING_FORM_UUID, "通报-新网科技"),
            ("会议纪要", self.mod.MEETING_MINUTES_FORM_UUID, "会议纪要-新网科技"),
        ]
        for document_type, form_uuid, source_form in cases:
            with self.subTest(documentType=document_type):
                self.assertEqual(self.mod.form_uuid_for_document_type(document_type), form_uuid)
                self.assertEqual(
                    self.mod.get_form_config({"documentType": document_type})["sourceForm"],
                    source_form,
                )
                self.assertEqual(
                    self.mod.get_source_field_config({"documentType": document_type})["documentTitle"],
                    "textField_m5f4ft0m",
                )

    def test_formal_payload_fills_target_document_type_from_uuid(self):
        cases = [
            (self.mod.REPORT_FORM_UUID, "报告"),
            (self.mod.BRIEFING_FORM_UUID, "通报"),
            (self.mod.MEETING_MINUTES_FORM_UUID, "会议纪要"),
        ]
        for form_uuid, document_type in cases:
            with self.subTest(formUuid=form_uuid):
                payload = {
                    "mode": "formal",
                    "sourceFormUuid": form_uuid,
                    "sourceFormInstId": "FINST-TARGET-001",
                    "processInstanceId": "PROC-TARGET-001",
                    "taskId": "TASK-TARGET-001",
                    "currentActivityId": "node_ai_review",
                    "triggerUserId": "trigger001",
                    "notifyDrafterUserId": "drafter001",
                    "notifyReviewerUserIds": ["reviewer001"],
                    "formDetailUrl": "https://example.com/detail?formInstId=FINST-TARGET-001",
                    "documentTitle": "标题",
                    "summary": "摘要",
                    "bodyText": "正文",
                    "documentNo": "DOC-001",
                }
                self.mod.hydrate_formal_payload(payload)
                self.assertEqual(payload["documentType"], document_type)

    def test_flow_diagnostics_writeback_updates_only_diagnostic_field(self):
        old_field = os.environ.get("YIDA_REQUEST_FLOW_DIAGNOSTICS_FIELD_ID")
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        captured = {}
        try:
            os.environ["YIDA_REQUEST_FLOW_DIAGNOSTICS_FIELD_ID"] = "textareaField_flowdiag001"
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token-secret"

            def fake_update_source_record(payload, form_data):
                captured["payload"] = payload
                captured["form_data"] = form_data

            self.mod.update_source_record = fake_update_source_record
            payload = {
                "mode": "formal",
                "requestId": "formal-flowdiag-001",
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-FLOWDIAG-001",
                "processInstanceId": "PROC-FLOWDIAG-001",
                "taskId": "TASK-FLOWDIAG-001",
                "currentActivityId": "node_ai_review",
                "targetActivityId": "sid-restartevent",
                "flowTaskUserId": "approver-flowdiag-001",
                "bodyText": "diagnostic body must not be written",
                "_restartAttempts": [
                    {
                        "stage": "operationRecords",
                        "method": "GET",
                        "queryShape": ["appType", "env", "language", "processInstanceId", "systemToken", "userId"],
                        "env": "vpc",
                        "result": "success",
                        "recordCount": 2,
                        "currentTodoCount": 1,
                        "currentTodoSummaries": [
                            {
                                "type": "TODO",
                                "taskId": "TASK***-001",
                                "activityId": "node_ai_review",
                                "operatorName": "审批人",
                                "operatorUserId": "appr***-001",
                                "isCurrentTask": True,
                            }
                        ],
                    },
                    {
                        "stage": "restartContextSelected",
                        "taskId": "TASK***-001",
                        "currentActivityId": "node_ai_review",
                        "targetActivityId": "sid-restartevent",
                        "userId": "appr***-001",
                        "operatorUserId": "appr***-001",
                        "operatorName": "审批人",
                    },
                    {
                        "stage": "restartInstance",
                        "requestShape": ["appType", "currentActivityId", "procInstanceId", "taskId", "userId"],
                        "statusCode": 403,
                        "responsePreview": "Forbidden system-token-secret access_token=access-token-secret",
                    },
                ],
            }
            result = {
                "requestId": "formal-flowdiag-001",
                "status": "flow_pending",
                "routeDecision": "return_to_drafter",
                "flowActionWarning": "DingTalk Yida restartInstance failed",
                "warnings": ["DingTalk Yida restartInstance failed"],
                "restartAttempts": payload["_restartAttempts"],
            }
            warning = self.mod.safe_write_flow_diagnostics(payload, result)
            self.assertEqual(warning, "")
            self.assertEqual(list(captured["form_data"].keys()), ["textareaField_flowdiag001"])
            text = captured["form_data"]["textareaField_flowdiag001"]
            diagnostics = json.loads(text)
            self.assertEqual(diagnostics["requestId"], "formal-flowdiag-001")
            self.assertEqual(diagnostics["finalStatus"], "flow_pending")
            self.assertEqual(diagnostics["routeDecision"], "return_to_drafter")
            self.assertEqual(diagnostics["operationRecords"]["latest"]["recordCount"], 2)
            self.assertEqual(diagnostics["restartContextSelected"]["operatorName"], "审批人")
            self.assertNotIn("diagnostic body must not be written", text)
            self.assertNotIn("system-token-secret", text)
            self.assertNotIn("access-token-secret", text)
        finally:
            restore_env("YIDA_REQUEST_FLOW_DIAGNOSTICS_FIELD_ID", old_field)
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)

    def test_flow_diagnostics_writeback_skips_when_source_form_has_no_diagnostics_field(self):
        old_field = os.environ.get("YIDA_REQUEST_FLOW_DIAGNOSTICS_FIELD_ID")
        try:
            os.environ.pop("YIDA_REQUEST_FLOW_DIAGNOSTICS_FIELD_ID", None)
            self.mod.update_source_record = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("diagnostics writeback should be skipped"))
            warning = self.mod.safe_write_flow_diagnostics(
                {
                    "mode": "formal",
                    "requestId": "formal-flowdiag-skip-001",
                    "sourceFormUuid": self.mod.NOTICE_FORM_UUID,
                },
                {
                    "requestId": "formal-flowdiag-skip-001",
                    "status": "flow_pending",
                    "routeDecision": "return_to_drafter",
                },
            )
            self.assertIn("YIDA_FLOW_DIAGNOSTICS_FIELD_ID is not configured", warning)
        finally:
            restore_env("YIDA_REQUEST_FLOW_DIAGNOSTICS_FIELD_ID", old_field)

    def test_mark_formal_processing_resets_existing_ai_fields(self):
        captured = {}

        def fake_update_source_record(payload, form_data, ignore_empty=True):
            captured["form_data"] = form_data
            captured["ignore_empty"] = ignore_empty

        self.mod.update_source_record = fake_update_source_record
        payload = {
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "documentType": "请示",
        }
        self.mod.mark_formal_processing(payload, 2)
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        source_fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]
        self.assertEqual(captured["form_data"][fields["status"]], "审查中")
        self.assertEqual(captured["form_data"][fields["reviewCount"]], 2)
        self.assertEqual(captured["form_data"][fields["conclusion"]], "")
        self.assertEqual(captured["form_data"][fields["riskSummary"]], "")
        self.assertEqual(captured["form_data"][fields["redCount"]], 0)
        self.assertEqual(captured["form_data"][fields["yellowCount"]], 0)
        self.assertEqual(captured["form_data"][fields["blueCount"]], 0)
        self.assertEqual(captured["form_data"][fields["reviewTime"]], "")
        self.assertEqual(captured["form_data"][fields["recordId"]], "")
        self.assertEqual(captured["form_data"][fields["detailTable"]], [])
        self.assertFalse(captured["ignore_empty"])
        self.assertNotIn(source_fields["documentTitle"], captured["form_data"])
        self.assertNotIn(source_fields["summary"], captured["form_data"])
        self.assertNotIn(source_fields["bodyRichText"], captured["form_data"])

    def test_mark_formal_processing_clears_existing_detail_row_content(self):
        captured = {}
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]

        def fake_update_source_record(payload, form_data, ignore_empty=True):
            captured["form_data"] = form_data
            captured["ignore_empty"] = ignore_empty

        self.mod.update_source_record = fake_update_source_record
        payload = {
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "documentType": "请示",
            "_sourceAiDetailRows": [
                {
                    "rowId": "ROW-001",
                    "id": "ID-001",
                    fields["detailIssueTitle"]: "上一轮问题",
                    fields["detailRiskLevel"]: "黄色预警",
                    "{}_id".format(fields["detailRiskLevel"]): "option-yellow",
                    fields["detailDescription"]: "上一轮说明",
                    fields["detailSuggestion"]: "上一轮建议",
                },
                {
                    "rowId": "ROW-002",
                    fields["detailIssueTitle"]: "上一轮问题2",
                    fields["detailLocation"]: "正文",
                },
            ],
        }
        self.mod.mark_formal_processing(payload, 2)
        rows = captured["form_data"][fields["detailTable"]]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["rowId"], "ROW-001")
        self.assertEqual(rows[0]["id"], "ID-001")
        self.assertEqual(rows[0][fields["detailIssueTitle"]], "")
        self.assertEqual(rows[0][fields["detailRiskLevel"]], "")
        self.assertEqual(rows[0][fields["detailDescription"]], "")
        self.assertEqual(rows[0][fields["detailSuggestion"]], "")
        self.assertNotIn("{}_id".format(fields["detailRiskLevel"]), rows[0])
        self.assertEqual(rows[1]["rowId"], "ROW-002")
        self.assertEqual(rows[1][fields["detailIssueTitle"]], "")
        self.assertEqual(rows[1][fields["detailLocation"]], "")
        self.assertFalse(captured["ignore_empty"])

    def test_mark_formal_processing_clears_ai_risk_detail_count_on_repeat(self):
        captured = {}
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        old_count_field = fields.get("aiRiskDetailCount")
        fields["aiRiskDetailCount"] = "numberField_ai_detail_count"

        def fake_update_source_record(payload, form_data, ignore_empty=True):
            captured["form_data"] = form_data
            captured["ignore_empty"] = ignore_empty

        self.mod.update_source_record = fake_update_source_record
        try:
            payload = {
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "_sourceAiDetailRows": [
                    {
                        "rowId": "ROW-001",
                        fields["detailIssueTitle"]: "Old issue",
                    },
                ],
            }
            self.mod.mark_formal_processing(payload, 2)
            self.assertEqual(captured["form_data"][fields["aiRiskDetailCount"]], 0)
            self.assertEqual(captured["form_data"][fields["reviewCount"]], 2)
            self.assertFalse(captured["ignore_empty"])
        finally:
            if old_count_field is None:
                fields.pop("aiRiskDetailCount", None)
            else:
                fields["aiRiskDetailCount"] = old_count_field

    def test_mark_formal_processing_first_review_keeps_ai_output_fields(self):
        captured = {}

        def fake_update_source_record(payload, form_data, ignore_empty=True):
            captured["form_data"] = form_data
            captured["ignore_empty"] = ignore_empty

        self.mod.update_source_record = fake_update_source_record
        payload = {
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "documentType": "请示",
        }
        self.mod.mark_formal_processing(payload, 1)
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        source_fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]
        self.assertEqual(captured["form_data"], {
            fields["status"]: "审查中",
            fields["reviewCount"]: 1,
        })
        self.assertTrue(captured["ignore_empty"])
        self.assertNotIn(fields["conclusion"], captured["form_data"])
        self.assertNotIn(fields["riskSummary"], captured["form_data"])
        self.assertNotIn(fields["detailTable"], captured["form_data"])
        self.assertNotIn(source_fields["documentTitle"], captured["form_data"])
        self.assertNotIn(source_fields["summary"], captured["form_data"])
        self.assertNotIn(source_fields["bodyRichText"], captured["form_data"])

    def test_safe_mark_formal_processing_verifies_source_writeback_success(self):
        captured = {}
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        source_fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]

        def fake_update_source_record(payload, form_data, ignore_empty=True):
            captured["form_data"] = form_data
            captured["ignore_empty"] = ignore_empty

        def fake_fetch_form_instance(payload, form_inst_id):
            captured["verify_form_inst_id"] = form_inst_id
            return {
                "success": True,
                "result": {
                    "data": {
                        "formInstId": form_inst_id,
                        "formData": {
                            fields["status"]: "审查中",
                            fields["reviewCount"]: 2,
                            fields["conclusion"]: "",
                            fields["riskSummary"]: "",
                            fields["redCount"]: 0,
                            fields["yellowCount"]: 0,
                            fields["blueCount"]: 0,
                            fields["reviewTime"]: "",
                            fields["recordId"]: "",
                            fields["detailTable"]: [],
                        },
                    },
                },
            }

        self.mod.update_source_record = fake_update_source_record
        self.mod.fetch_dingtalk_yida_form_instance_by_id = fake_fetch_form_instance
        payload = {
            "mode": "formal",
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-VERIFY-OK",
            "documentType": "请示",
            "aiReviewCount": 1,
        }
        warning = self.mod.safe_mark_formal_processing(payload, 2)
        self.assertEqual(warning, "")
        self.assertFalse(captured["ignore_empty"])
        self.assertEqual(captured["verify_form_inst_id"], "FINST-VERIFY-OK")
        self.assertEqual(captured["form_data"][fields["status"]], "审查中")
        self.assertEqual(captured["form_data"][fields["reviewCount"]], 2)
        self.assertNotIn(source_fields["documentTitle"], captured["form_data"])
        self.assertNotIn(source_fields["summary"], captured["form_data"])
        self.assertNotIn(source_fields["bodyRichText"], captured["form_data"])
        self.assertEqual(payload["_formalResetVerifyDetail"]["actual"]["reviewCount"], 2)
        self.assertEqual(payload["_formalResetVerifyDetail"]["mismatches"], [])

    def test_safe_mark_formal_processing_reports_verify_failure(self):
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        self.mod.update_source_record = lambda *args, **kwargs: None
        self.mod.fetch_dingtalk_yida_form_instance_by_id = lambda payload, form_inst_id: {
            "success": True,
            "result": {
                "data": {
                    "formInstId": form_inst_id,
                    "formData": {
                        fields["status"]: "审查完成",
                        fields["reviewCount"]: 1,
                        fields["conclusion"]: "建议退回修改",
                        fields["riskSummary"]: "上一轮摘要",
                        fields["redCount"]: 1,
                        fields["yellowCount"]: 0,
                        fields["blueCount"]: 0,
                        fields["reviewTime"]: 1780000000000,
                        fields["recordId"]: "REC-OLD",
                        fields["detailTable"]: [{"rowId": "ROW-OLD", fields["detailIssueTitle"]: "旧问题"}],
                    },
                },
            },
        }
        payload = {
            "mode": "formal",
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-VERIFY-FAIL",
            "documentType": "请示",
            "aiReviewCount": 1,
        }
        warning = self.mod.safe_mark_formal_processing(payload, 2)
        self.assertIn("processing writeback skipped", warning)
        self.assertEqual(payload["_formalResetFailureCode"], "FORMAL_RESET_VERIFY_FAILED")
        mismatches = " ".join(payload["_formalResetVerifyDetail"]["mismatches"])
        self.assertIn("AI review status expected", mismatches)
        self.assertIn("AI review count expected", mismatches)
        self.assertIn("detailTable expected no visible content", mismatches)

    def test_formal_reset_accepts_empty_detail_rows_but_reports_row_count(self):
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        form_data = {
            fields["status"]: "审查中",
            fields["reviewCount"]: 2,
            fields["conclusion"]: "",
            fields["riskSummary"]: "",
            fields["redCount"]: 0,
            fields["yellowCount"]: 0,
            fields["blueCount"]: 0,
            fields["reviewTime"]: "",
            fields["recordId"]: "",
            fields["detailTable"]: [
                {
                    "rowId": "ROW-001",
                    fields["detailIssueTitle"]: "",
                    fields["detailDescription"]: "",
                    fields["detailSuggestion"]: "",
                },
                {
                    fields["detailIssueTitle"]: "",
                    fields["detailLocation"]: "",
                },
            ],
        }
        mismatches = self.mod.formal_reset_mismatches(fields, form_data, 2)
        actual = self.mod.formal_reset_actual_summary(fields, form_data)
        self.assertEqual(mismatches, [])
        self.assertEqual(actual["detailTableRows"], 2)
        self.assertFalse(actual["detailTableHasVisibleContent"])

    def test_safe_mark_formal_processing_resolves_source_form_instance_id_for_writeback(self):
        captured = {}
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        self.mod.dingtalk_yida_openapi_context = lambda payload: (
            self.mod.APP_TYPE_DEFAULT,
            "user001",
            "system-token",
            "access-token",
        )

        def fake_resolve_context(payload, require_activity):
            payload["sourceFormInstId"] = "FINST-RESOLVED-RESET"
            payload["formInstId"] = "FINST-RESOLVED-RESET"
            return True

        def fake_openapi_request(payload, method, url, body, action, access_token=None):
            captured["method"] = method
            captured["url"] = url
            captured["body"] = body
            captured["action"] = action
            return {"success": True}

        def fake_fetch_form_instance(payload, form_inst_id):
            captured["verify_form_inst_id"] = form_inst_id
            return {
                "success": True,
                "result": {
                    "data": {
                        "formInstId": form_inst_id,
                        "formData": {
                            fields["status"]: "审查中",
                            fields["reviewCount"]: 1,
                        },
                    },
                },
            }

        self.mod.resolve_official_process_context = fake_resolve_context
        self.mod.dingtalk_yida_openapi_request = fake_openapi_request
        self.mod.fetch_dingtalk_yida_form_instance_by_id = fake_fetch_form_instance
        payload = {
            "mode": "formal",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "processInstanceId": "PROC-RESET-RESOLVE",
            "documentType": "请示",
        }
        warning = self.mod.safe_mark_formal_processing(payload, 1)
        self.assertEqual(warning, "")
        self.assertEqual(payload["sourceFormInstId"], "FINST-RESOLVED-RESET")
        self.assertEqual(captured["body"]["formInstanceId"], "FINST-RESOLVED-RESET")
        self.assertEqual(captured["verify_form_inst_id"], "FINST-RESOLVED-RESET")

    def test_safe_mark_formal_processing_uses_distinct_source_form_instance_id_directly(self):
        captured = {}
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        self.mod.dingtalk_yida_openapi_context = lambda payload: (
            self.mod.APP_TYPE_DEFAULT,
            "user001",
            "system-token",
            "access-token",
        )
        self.mod.fetch_dingtalk_yida_process_instance = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("distinct sourceFormInstId must not be replaced from process context")
        )

        def fake_openapi_request(payload, method, url, body, action, access_token=None):
            captured["body"] = body
            return {"success": True}

        def fake_fetch_form_instance(payload, form_inst_id):
            captured["verify_form_inst_id"] = form_inst_id
            return {
                "success": True,
                "result": {
                    "data": {
                        "formInstId": form_inst_id,
                        "formData": {
                            fields["status"]: "审查中",
                            fields["reviewCount"]: 1,
                        },
                    },
                },
            }

        self.mod.dingtalk_yida_openapi_request = fake_openapi_request
        self.mod.fetch_dingtalk_yida_form_instance_by_id = fake_fetch_form_instance
        payload = {
            "mode": "formal",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-DIRECT-001",
            "processInstanceId": "PROC-DIRECT-001",
            "documentType": "请示",
        }
        warning = self.mod.safe_mark_formal_processing(payload, 1)
        self.assertEqual(warning, "")
        self.assertEqual(captured["body"]["formInstanceId"], "FINST-DIRECT-001")
        self.assertEqual(captured["verify_form_inst_id"], "FINST-DIRECT-001")
        self.assertFalse(payload["_formalResetPrepareDetail"]["sourceFormInstIdEqualsProcessInstanceId"])
        self.assertEqual(payload["_formalResetPrepareDetail"]["sourceFormInstIdSource"], "payload.sourceFormInstId")

    def test_safe_mark_formal_processing_uses_form_instance_id_when_source_alias_equals_process_id(self):
        captured = {}
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        process_id = "35129688-a370-497c-af84-936e1870494b"
        self.mod.dingtalk_yida_openapi_context = lambda payload: (
            self.mod.APP_TYPE_DEFAULT,
            "user001",
            "system-token",
            "access-token",
        )
        self.mod.fetch_dingtalk_yida_process_instance = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("trusted formInstanceId must avoid processInstanceInfo lookup")
        )

        def fake_openapi_request(payload, method, url, body, action, access_token=None):
            captured["body"] = body
            return {"success": True}

        def fake_fetch_form_instance(payload, form_inst_id):
            captured["verify_form_inst_id"] = form_inst_id
            return {
                "success": True,
                "result": {
                    "data": {
                        "formInstId": form_inst_id,
                        "formData": {
                            fields["status"]: self.mod.formal_reset_expected_summary(1)["status"],
                            fields["reviewCount"]: 1,
                        },
                    },
                },
            }

        self.mod.dingtalk_yida_openapi_request = fake_openapi_request
        self.mod.fetch_dingtalk_yida_form_instance_by_id = fake_fetch_form_instance
        payload = {
            "mode": "formal",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": process_id,
            "formInstanceId": "FINST-REAL-FROM-CONNECTOR",
            "processInstanceId": process_id,
            "documentType": "request",
        }
        warning = self.mod.safe_mark_formal_processing(payload, 1)
        self.assertEqual(warning, "")
        self.assertEqual(payload["sourceFormInstId"], "FINST-REAL-FROM-CONNECTOR")
        self.assertEqual(payload["sourceFormInstIdSource"], "payload.formInstanceId")
        self.assertEqual(captured["body"]["formInstanceId"], "FINST-REAL-FROM-CONNECTOR")
        self.assertEqual(captured["verify_form_inst_id"], "FINST-REAL-FROM-CONNECTOR")

    def test_safe_mark_formal_processing_rejects_equal_source_process_id(self):
        process_id = "7707e1bc-8e03-464b-80c3-8f9bed53295a"
        self.mod.fetch_dingtalk_yida_process_instance = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("invalid sourceFormInstId must fail before processInstanceInfo lookup")
        )
        payload = {
            "mode": "formal",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": process_id,
            "processInstanceId": process_id,
            "documentType": "request",
        }
        warning = self.mod.safe_mark_formal_processing(payload, 1)
        self.assertIn("sourceFormInstId equals processInstanceId", warning)
        self.assertEqual(payload["_formalResetFailureCode"], "FORMAL_RESET_FAILED")
        self.assertTrue(any(
            item.get("errorCode") == "SOURCE_FORM_INST_ID_INVALID"
            for item in payload.get("_restartAttempts") or []
        ))

    def test_safe_mark_formal_processing_allows_process_connector_same_process_form_id(self):
        captured = {}
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        process_id = "7707e1bc-8e03-464b-80c3-8f9bed53295a"
        self.mod.dingtalk_yida_openapi_context = lambda payload: (
            self.mod.APP_TYPE_DEFAULT,
            "user001",
            "system-token",
            "access-token",
        )
        self.mod.fetch_dingtalk_yida_process_instance = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("allowed same-id process form must not require processInstanceInfo lookup")
        )

        def fake_openapi_request(payload, method, url, body, action, access_token=None):
            captured.setdefault("calls", []).append({
                "method": method,
                "url": url,
                "body": body,
                "action": action,
            })
            return {"success": True}

        def fake_fetch_form_instance(payload, form_inst_id):
            captured["verify_form_inst_id"] = form_inst_id
            return {
                "success": True,
                "result": {
                    "data": {
                        "formInstId": form_inst_id,
                        "formData": {
                            fields["status"]: "审查中",
                            fields["reviewCount"]: 1,
                        },
                    },
                },
            }

        self.mod.dingtalk_yida_openapi_request = fake_openapi_request
        self.mod.fetch_dingtalk_yida_form_instance_by_id = fake_fetch_form_instance
        payload = {
            "mode": "formal",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": process_id,
            "processInstanceId": process_id,
            "triggerSource": "yida_process_connector",
            "documentType": "请示",
        }
        warning = self.mod.safe_mark_formal_processing(payload, 1)
        self.assertEqual(warning, "")
        self.assertEqual(payload["sourceFormInstId"], process_id)
        self.assertEqual(payload["sourceFormInstIdSource"], "payload.sourceFormInstId")
        self.assertEqual(captured["calls"][0]["body"]["formInstanceId"], process_id)
        self.assertEqual(captured["verify_form_inst_id"], process_id)
        self.assertTrue(payload["_formalResetPrepareDetail"]["sourceFormInstIdEqualsProcessInstanceId"])
        self.assertEqual(payload["_formalResetPrepareDetail"]["sourceFormInstIdSource"], "payload.sourceFormInstId")

    def test_safe_mark_formal_processing_overrides_stale_document_no_from_process_context(self):
        calls = []
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        source_fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]
        process_id = "47a2fe7f-0bbe-41df-af2f-211b6faace4f"
        self.mod.dingtalk_yida_openapi_context = lambda payload: (
            self.mod.APP_TYPE_DEFAULT,
            "user001",
            "system-token",
            "access-token",
        )

        def fake_fetch_process_instance(payload, queried_process_id):
            self.assertEqual(queried_process_id, process_id)
            return {
                "processInstanceId": process_id,
                "formUuid": self.mod.REQUEST_FORM_UUID,
                "formInstId": "FINST-ACTUAL-0095",
                "formData": {
                    source_fields["documentNo"]: "XW-2026-0095",
                },
            }

        self.mod.fetch_dingtalk_yida_process_instance = fake_fetch_process_instance
        self.mod.dingtalk_yida_openapi_request = lambda *args, **kwargs: calls.append(args) or {"success": True}
        self.mod.fetch_dingtalk_yida_form_instance_by_id = lambda payload, form_inst_id: {
            "success": True,
            "result": {
                "data": {
                    "formInstId": form_inst_id,
                    "formData": {
                        fields["status"]: "审查中",
                        fields["reviewCount"]: 1,
                    },
                },
            },
        }
        payload = {
            "mode": "formal",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "processInstanceId": process_id,
            "documentNo": "XW-2026-0094",
            "documentType": "请示",
        }
        warning = self.mod.safe_mark_formal_processing(payload, 1)
        self.assertEqual(warning, "")
        self.assertEqual(payload["sourceFormInstId"], "FINST-ACTUAL-0095")
        self.assertEqual(payload["documentNo"], "XW-2026-0095")
        self.assertEqual(payload["documentNoSource"], "processInstanceInfo.formData")
        self.assertEqual(payload["_previousDocumentNo"], "XW-2026-0094")
        self.assertEqual(payload["_previousDocumentNoSource"], "payload.documentNo")
        write_call = next(item for item in calls if len(item) > 3 and isinstance(item[3], dict) and item[3].get("formInstanceId"))
        self.assertEqual(write_call[3]["formInstanceId"], "FINST-ACTUAL-0095")
        self.assertTrue(any(
            item.get("stage") == "sourceFormInstIdResolve" and item.get("result") == "documentNoOverride"
            for item in payload.get("_restartAttempts") or []
        ))
        self.assertEqual(payload["_formalResetPrepareDetail"]["documentNoSource"], "processInstanceInfo.formData")
        self.assertEqual(payload["_formalResetPrepareDetail"]["previousDocumentNoSource"], "payload.documentNo")

    def test_source_writeback_filters_non_ai_business_fields(self):
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        payload = {
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "documentType": "请示",
        }
        filtered = self.mod.filter_source_writeback_fields(payload, {
            fields["status"]: "审查完成",
            "textareaField_m5upbosi": "",
            "editorField_m553lkky": "",
            "employeeField_m1od3yib": [],
        })
        self.assertEqual(filtered, {fields["status"]: "审查完成"})

    def test_source_writeback_allows_only_ai_generated_summary_business_field(self):
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        source_fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]
        payload = {
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "documentType": "请示",
            "_summaryGeneratedByAi": True,
        }
        filtered = self.mod.filter_source_writeback_fields(payload, {
            fields["status"]: "审查完成",
            source_fields["summary"]: "AI生成摘要",
            source_fields["documentTitle"]: "不应写回标题",
            source_fields["bodyRichText"]: "不应写回正文",
            source_fields["attachments"]: [],
        })
        self.assertEqual(filtered, {
            fields["status"]: "审查完成",
            source_fields["summary"]: "AI生成摘要",
        })

    def test_update_source_record_requires_source_form_instance_id(self):
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "user001"
            self.mod.get_dingtalk_access_token = lambda: "token"
            self.mod.yida_post = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("legacy yida_post must not be called"))
            self.mod.http_request = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("official update must not run without form instance id"))
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "triggerUserId": "user001",
            }
            with self.assertRaises(self.mod.ReviewError) as ctx:
                self.mod.update_source_record(payload, {"textField_x": "value"})
            self.assertIn("sourceFormInstId is required for official form writeback", str(ctx.exception))
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)

    def test_validate_formal_requires_strong_instance_identity_by_default(self):
        payload = {
            "mode": "formal",
            "requestId": "formal-DOC-ONLY-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "documentType": "request",
            "documentTitle": "title",
            "bodyText": "body",
            "documentNo": "DOC-ONLY-001",
        }
        with self.assertRaises(self.mod.ReviewError) as ctx:
            self.mod.validate_payload(payload)
        self.assertIn("sourceFormInstId or processInstanceId", str(ctx.exception))

    def test_update_source_record_resolves_form_instance_by_document_no(self):
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        old_allow_lookup = os.environ.get("YIDA_ALLOW_DOCUMENT_NO_ONLY_LOOKUP")
        captured = {}
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "user001"
            os.environ["YIDA_ALLOW_DOCUMENT_NO_ONLY_LOOKUP"] = "true"
            self.mod.get_dingtalk_access_token = lambda: "access-token"
            self.mod.yida_post = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("legacy yida_post must not be called"))
            self.mod.yida_get = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("legacy yida_get must not be called"))

            def fake_http_request(method, url, headers=None, json_body=None, **kwargs):
                if "/v2.0/yida/forms/instances/ids/" in url:
                    return FakeResponse(200, {"data": ["FINST-DOC-ONLY-001"]})
                if "/v1.0/yida/processes/instanceIds" in url:
                    return FakeResponse(200, {"data": []})
                if "/v2.0/yida/forms/instances" in url:
                    captured["method"] = method
                    captured["url"] = url
                    captured["body"] = json_body
                    return FakeResponse(200, {"success": True})
                raise AssertionError("unexpected request {}".format(url))

            self.mod.http_request = fake_http_request
            fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
            payload = {
                "mode": "formal",
                "requestId": "formal-DOC-ONLY-001",
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "documentType": "request",
                "documentNo": "DOC-ONLY-001",
            }
            self.mod.update_source_record(payload, {fields["status"]: "processing"})
            self.assertEqual(payload["sourceFormInstId"], "FINST-DOC-ONLY-001")
            self.assertEqual(captured["method"], "PUT")
            self.assertEqual(captured["body"]["formInstanceId"], "FINST-DOC-ONLY-001")
            self.assertIn("/v2.0/yida/forms/instances", captured["url"])
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)
            restore_env("YIDA_ALLOW_DOCUMENT_NO_ONLY_LOOKUP", old_allow_lookup)

    def test_update_source_record_ranks_same_document_no_candidates_by_submit_time(self):
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        old_allow_lookup = os.environ.get("YIDA_ALLOW_DOCUMENT_NO_ONLY_LOOKUP")
        captured = {}
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "user001"
            os.environ["YIDA_ALLOW_DOCUMENT_NO_ONLY_LOOKUP"] = "true"
            self.mod.get_dingtalk_access_token = lambda: "access-token"
            self.mod.yida_post = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("legacy yida_post must not be called"))
            self.mod.yida_get = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("legacy yida_get must not be called"))

            source_fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]
            write_fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]

            def fake_http_request(method, url, headers=None, json_body=None, **kwargs):
                if "/v2.0/yida/forms/instances/ids/" in url:
                    return FakeResponse(200, {"data": ["FINST-OLD-001", "FINST-NEW-001"]})
                if "/v1.0/yida/processes/instanceIds" in url:
                    return FakeResponse(200, {"data": []})
                if "/v2.0/yida/forms/instances" in url:
                    captured["body"] = json_body
                    return FakeResponse(200, {"success": True})
                raise AssertionError("unexpected request {}".format(url))

            def fake_http_post(url, headers=None, json_body=None, **kwargs):
                form_inst_id = json_body["formInstanceIdList"][0]
                modified_at = 1780470000000 if form_inst_id == "FINST-OLD-001" else 1780470942000
                return FakeResponse(200, {
                    "result": [
                        {
                            "formInstanceId": form_inst_id,
                            "formUuid": self.mod.REQUEST_FORM_UUID,
                            "instanceValue": json.dumps({
                                source_fields["documentNo"]: "DOC-SAME-001",
                                source_fields["documentTitle"]: "same title",
                                "form_inst_modified_time": modified_at,
                            }),
                        }
                    ]
                })

            self.mod.http_request = fake_http_request
            self.mod.http_post = fake_http_post
            payload = {
                "mode": "formal",
                "requestId": "formal-DOC-SAME-001-1780470942119",
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "documentType": "request",
                "documentNo": "DOC-SAME-001",
                "documentTitle": "same title",
            }
            self.mod.update_source_record(payload, {write_fields["status"]: "processing"})
            self.assertEqual(payload["sourceFormInstId"], "FINST-NEW-001")
            self.assertEqual(captured["body"]["formInstanceId"], "FINST-NEW-001")
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)
            restore_env("YIDA_ALLOW_DOCUMENT_NO_ONLY_LOOKUP", old_allow_lookup)

    def test_formal_hydrates_payload_from_process_instance(self):
        fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]
        calls = []

        def fake_yida_get(app_type, path, params):
            calls.append((app_type, path, params))
            return {
                "success": True,
                "result": {
                    "data": {
                        "formInstId": "FINST-001",
                        "taskList": [
                            {
                                "taskId": "TASK-AI-001",
                                "activityId": "node_ai_review",
                                "taskName": "AI自动审查",
                                "taskStatus": "RUNNING",
                            }
                        ],
                        "data": {
                            fields["documentTitle"]: "关于采购测试设备的请示",
                            fields["summary"]: "采购测试设备",
                            fields["bodyRichText"]: [
                                {"type": "paragraph", "children": [{"text": "为保障项目交付，拟采购测试设备。"}]},
                            ],
                            fields["attachments"]: [{"name": "测试设备报价单.pdf"}],
                            fields["documentNo"]: "XW-2026-001",
                        },
                    },
                },
            }

        self.mod.yida_get = fake_yida_get
        payload = {
            "mode": "formal",
            "requestId": "formal-hydrate-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "processInstanceId": "PROC-001",
            "documentType": "请示",
            "triggerUserId": "user001",
        }
        self.mod.hydrate_formal_payload(payload)
        self.assertEqual(payload["documentTitle"], "关于采购测试设备的请示")
        self.assertEqual(payload["summary"], "采购测试设备")
        self.assertEqual(payload["documentNo"], "XW-2026-001")
        self.assertEqual(payload["sourceFormInstId"], "FINST-001")
        self.assertEqual(payload["taskId"], "TASK-AI-001")
        self.assertEqual(payload["currentActivityId"], "node_ai_review")
        self.assertIn("拟采购测试设备", payload["bodyText"])
        self.assertEqual(payload["attachmentTitles"], ["测试设备报价单.pdf"])
        self.assertIn("/v1/process/getInstanceById.json", calls[0][1])

    def test_formal_infers_source_form_from_process_instance(self):
        fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]

        def fake_yida_get(app_type, path, params):
            self.assertIn("/v1/process/getInstanceById.json", path)
            return {
                "success": True,
                "result": {
                    "data": {
                        "formInstId": "FINST-INFER-001",
                        "data": {
                            "__masterdata_form_uuid": self.mod.REQUEST_FORM_UUID,
                            fields["documentTitle"]: "Infer source form",
                            fields["summary"]: "Infer",
                            fields["bodyRichText"]: [{"type": "paragraph", "children": [{"text": "body"}]}],
                            fields["documentNo"]: "XW-INFER-001",
                        },
                    },
                },
            }

        self.mod.yida_get = fake_yida_get
        payload = {
            "mode": "formal",
            "requestId": "formal-infer-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "processInstanceId": "PROC-INFER-001",
        }
        self.mod.hydrate_formal_payload(payload)
        self.assertEqual(payload["sourceFormUuid"], self.mod.REQUEST_FORM_UUID)
        self.assertEqual(payload["documentType"], "请示")
        self.assertEqual(payload["documentTitle"], "Infer source form")

    def test_formal_fetches_source_instance_from_dingtalk_openapi(self):
        fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        old_enabled = os.environ.get("DINGTALK_YIDA_SOURCE_INSTANCE_ENABLED")
        captured = {}
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "user-001"
            os.environ.pop("DINGTALK_YIDA_SOURCE_INSTANCE_ENABLED", None)

            self.mod.get_dingtalk_access_token = lambda: "access-token"

            def fake_http_get(url, headers=None, params=None, **kwargs):
                captured["url"] = url
                captured["headers"] = headers
                captured["params"] = params
                return FakeResponse(200, {
                    "processInstanceId": "PROC-OPENAPI-001",
                    "formUuid": self.mod.REQUEST_FORM_UUID,
                    "formInstId": "FINST-OPENAPI-001",
                    "taskList": [
                        {
                            "taskId": "TASK-OPENAPI-001",
                            "activityId": "node_openapi_ai_review",
                            "taskName": "AI鑷姩瀹℃煡",
                            "taskStatus": "RUNNING",
                        }
                    ],
                    "formData": {
                        fields["documentTitle"]: "OpenAPI source form",
                        fields["summary"]: "OpenAPI summary",
                        fields["bodyRichText"]: [{"type": "paragraph", "children": [{"text": "OpenAPI body"}]}],
                        fields["documentNo"]: "XW-OPENAPI-001",
                    },
                })

            self.mod.http_get = fake_http_get
            self.mod.yida_get = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("legacy web API should not be called"))

            payload = {
                "mode": "formal",
                "requestId": "formal-openapi-001",
                "appType": self.mod.APP_TYPE_DEFAULT,
                "processInstanceId": "PROC-OPENAPI-001",
            }
            self.mod.hydrate_formal_payload(payload)
            self.assertIn("/v1.0/yida/processes/instancesInfos/PROC-OPENAPI-001", captured["url"])
            self.assertEqual(captured["headers"]["x-acs-dingtalk-access-token"], "access-token")
            self.assertEqual(captured["params"]["systemToken"], "system-token")
            self.assertEqual(payload["sourceFormUuid"], self.mod.REQUEST_FORM_UUID)
            self.assertEqual(payload["sourceFormInstId"], "FINST-OPENAPI-001")
            self.assertEqual(payload["taskId"], "TASK-OPENAPI-001")
            self.assertEqual(payload["currentActivityId"], "node_openapi_ai_review")
            self.assertEqual(payload["documentTitle"], "OpenAPI source form")
            self.assertIn("OpenAPI body", payload["bodyText"])
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)
            restore_env("DINGTALK_YIDA_SOURCE_INSTANCE_ENABLED", old_enabled)

    @unittest.skip("legacy processInstanceId-as-formInstanceId fallback removed in v34")
    def test_formal_falls_back_to_dingtalk_form_instance_when_process_not_found(self):
        fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        old_retry = os.environ.get("DINGTALK_YIDA_SOURCE_INSTANCE_RETRY_SECONDS")
        calls = []
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "user-001"
            os.environ["DINGTALK_YIDA_SOURCE_INSTANCE_RETRY_SECONDS"] = ""
            self.mod.get_dingtalk_access_token = lambda: "access-token"

            def fake_http_get(url, headers=None, params=None, **kwargs):
                calls.append(("GET", url, params))
                return FakeResponse(500, {
                    "code": "innerError",
                    "message": "宜搭服务内部异常信息:数据不存在或已删除",
                }, text='{"code":"innerError","message":"数据不存在或已删除"}')

            def fake_http_post(url, headers=None, json_body=None, **kwargs):
                calls.append(("POST", url, json_body))
                if json_body["formUuid"] == self.mod.REQUEST_FORM_UUID:
                    return FakeResponse(200, {
                        "result": [
                            {
                                "formInstanceId": "FORM-INST-001",
                                "formUuid": self.mod.REQUEST_FORM_UUID,
                                "instanceValue": json.dumps({
                                    fields["documentTitle"]: "Fallback form title",
                                    fields["summary"]: "Fallback summary",
                                    fields["bodyRichText"]: [{"type": "paragraph", "children": [{"text": "Fallback body"}]}],
                                    fields["documentNo"]: "XW-FALLBACK-001",
                                }),
                            }
                        ]
                    })
                return FakeResponse(200, {"result": []})

            self.mod.http_get = fake_http_get
            self.mod.http_post = fake_http_post
            self.mod.yida_get = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("legacy web API should not be called"))

            payload = {
                "mode": "formal",
                "requestId": "formal-form-fallback-001",
                "appType": self.mod.APP_TYPE_DEFAULT,
                "processInstanceId": "FORM-INST-001",
            }
            self.mod.hydrate_formal_payload(payload)
            self.assertEqual(payload["sourceFormUuid"], self.mod.REQUEST_FORM_UUID)
            self.assertEqual(payload["sourceFormInstId"], "FORM-INST-001")
            self.assertNotIn("processInstanceId", payload)
            self.assertEqual(payload["documentTitle"], "Fallback form title")
            self.assertIn("Fallback body", payload["bodyText"])
            self.assertTrue(any(call[0] == "POST" and "/v1.0/yida/forms/instances/ids/query" in call[1] for call in calls))
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)
            restore_env("DINGTALK_YIDA_SOURCE_INSTANCE_RETRY_SECONDS", old_retry)

    def test_formal_does_not_treat_process_instance_id_as_form_instance_id(self):
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        old_retry = os.environ.get("DINGTALK_YIDA_SOURCE_INSTANCE_RETRY_SECONDS")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "user-001"
            os.environ["DINGTALK_YIDA_SOURCE_INSTANCE_RETRY_SECONDS"] = ""
            self.mod.get_dingtalk_access_token = lambda: "access-token"
            self.mod.http_get = lambda *args, **kwargs: FakeResponse(500, {"code": "innerError", "message": "not found"})
            self.mod.http_post = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("processInstanceId must not be queried as formInstanceId"))
            self.mod.yida_get = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("legacy web API should not be called"))

            payload = {
                "mode": "formal",
                "requestId": "formal-no-process-as-form-001",
                "appType": self.mod.APP_TYPE_DEFAULT,
                "processInstanceId": "FORM-INST-001",
            }
            with self.assertRaises(self.mod.ReviewError):
                self.mod.hydrate_formal_payload(payload)
            self.assertNotEqual(payload.get("sourceFormInstId"), "FORM-INST-001")
            self.assertEqual(payload.get("processInstanceId"), "FORM-INST-001")
            self.assertTrue(any(
                "processInstanceId was not reused as sourceFormInstId" in item
                for item in payload.get("_warnings") or []
            ))
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)
            restore_env("DINGTALK_YIDA_SOURCE_INSTANCE_RETRY_SECONDS", old_retry)

    def test_formal_uses_direct_payload_without_fetching_source_instance(self):
        fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]
        self.mod.fetch_source_instance = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("source instance should not be fetched"))
        payload = {
            "mode": "formal",
            "requestId": "formal-direct-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "__masterdata_form_uuid": self.mod.REQUEST_FORM_UUID,
            "__masterdata_form_inst_id": "FORM-DIRECT-001",
            "BPMS_GIVEN_PROC_INST_ID": "PROC-DIRECT-001",
            fields["documentTitle"]: "Direct title",
            fields["summary"]: "Direct summary",
            fields["bodyRichText"]: [{"type": "paragraph", "children": [{"text": "Direct body"}]}],
            fields["documentNo"]: "XW-DIRECT-001",
        }
        self.mod.hydrate_formal_payload(payload)
        self.assertEqual(payload["sourceFormUuid"], self.mod.REQUEST_FORM_UUID)
        self.assertEqual(payload["sourceFormInstId"], "FORM-DIRECT-001")
        self.assertEqual(payload["processInstanceId"], "PROC-DIRECT-001")
        self.assertEqual(payload["documentTitle"], "Direct title")
        self.assertIn("Direct body", payload["bodyText"])
        self.assertEqual(payload["documentNo"], "XW-DIRECT-001")

    def test_parse_plain_execution_body_accepts_delimited_direct_payload(self):
        parsed = self.mod.parse_plain_execution_body(
            "mode=formal|||requestId=formal-delimited-001|||sourceFormUuid=FORM-X|||documentTitle=Title|||bodyText=Body, with commas and \"quotes\""
        )
        self.assertEqual(parsed["mode"], "formal")
        self.assertEqual(parsed["requestId"], "formal-delimited-001")
        self.assertEqual(parsed["sourceFormUuid"], "FORM-X")
        self.assertEqual(parsed["bodyText"], "Body, with commas and \"quotes\"")

    def test_formal_normalizes_procinsid_aliases(self):
        payload = {
            "mode": "formal",
            "requestId": "formal-alias-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "procInsId": "8c69ea88-fe65-4852-90a5-7a3f4f2138a6",
            "title": "Alias title",
            "content": "Alias body",
            "docNo": "XW-ALIAS-001",
        }
        self.mod.fetch_source_instance = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("source instance should not be fetched"))
        self.mod.hydrate_formal_payload(payload)
        self.assertEqual(payload["processInstanceId"], "8c69ea88-fe65-4852-90a5-7a3f4f2138a6")
        self.assertEqual(payload["documentTitle"], "Alias title")
        self.assertEqual(payload["bodyText"], "Alias body")
        self.assertEqual(payload["documentNo"], "XW-ALIAS-001")

    def test_formal_normalizes_chinese_process_id_aliases(self):
        payload = {
            "mode": "formal",
            "requestId": "formal-cn-alias-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "表单标识": self.mod.REQUEST_FORM_UUID,
            "流程实例ID": "8c69ea88-fe65-4852-90a5-7a3f4f2138a6",
            "公文标题": "中文别名标题",
            "正文": "中文别名正文",
            "公文编号": "XW-CN-001",
        }
        self.mod.fetch_source_instance = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("source instance should not be fetched"))
        self.mod.hydrate_formal_payload(payload)
        self.assertEqual(payload["sourceFormUuid"], self.mod.REQUEST_FORM_UUID)
        self.assertEqual(payload["processInstanceId"], "8c69ea88-fe65-4852-90a5-7a3f4f2138a6")
        self.assertEqual(payload["documentTitle"], "中文别名标题")
        self.assertEqual(payload["bodyText"], "中文别名正文")
        self.assertEqual(payload["documentNo"], "XW-CN-001")

    def test_formal_parses_process_detail_url_procinsid(self):
        payload = {
            "mode": "formal",
            "requestId": "formal-url-001",
            "processDetailUrl": (
                "https://lqm1bd.aliwork.com/APP_HL6JOAPZ663QR164WQNM/processDetail/"
                "FORM-579A4A3E99314C77847A8924A5DEAFD4YHCX"
                "?procInsId=8c69ea88-fe65-4852-90a5-7a3f4f2138a6&corpid=dingb7"
            ),
            "title": "URL title",
            "content": "URL body",
        }
        self.mod.fetch_source_instance = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("source instance should not be fetched"))
        self.mod.hydrate_formal_payload(payload)
        self.assertEqual(payload["appType"], self.mod.APP_TYPE_DEFAULT)
        self.assertEqual(payload["sourceFormUuid"], self.mod.REQUEST_FORM_UUID)
        self.assertEqual(payload["processInstanceId"], "8c69ea88-fe65-4852-90a5-7a3f4f2138a6")
        self.assertEqual(payload["documentTitle"], "URL title")
        self.assertEqual(payload["bodyText"], "URL body")

    def test_process_detail_url_procinsid_overrides_wrong_payload_process_id(self):
        proc_ins_id = "9b612ac0-211d-419f-acc8-52e4a999e6d2"
        payload = {
            "mode": "formal",
            "requestId": "formal-url-override-001",
            "processDetailUrl": (
                "https://lqm1bd.aliwork.com/APP_HL6JOAPZ663QR164WQNM/processDetail/"
                "FORM-579A4A3E99314C77847A8924A5DEAFD4YHCX"
                "?procInsId={}&corpid=dingb7".format(proc_ins_id)
            ),
            "sourceFormInstId": proc_ins_id,
            "processInstanceId": "34b477a1-0000-4000-9000-00000000473f",
            "title": "URL override title",
            "content": "URL override body",
        }
        self.mod.fetch_source_instance = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("source instance should not be fetched"))
        self.mod.hydrate_formal_payload(payload)
        self.assertEqual(payload["processInstanceId"], proc_ins_id)
        self.assertEqual(payload["processInstanceIdSource"], "url.procInsId")
        self.assertNotEqual(payload.get("sourceFormInstId"), proc_ins_id)
        self.assertTrue(any(
            item.get("stage") == "processIdOverride"
            for item in payload.get("_restartAttempts") or []
        ))

    def test_request_id_is_not_used_as_process_instance_id(self):
        payload = {
            "mode": "formal",
            "requestId": "formal-063e336c-9fa5-4ca9-828c-a56dc3abb3fb",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "documentTitle": "Request id title",
            "bodyText": "Request id body",
            "sourceFormInstId": "FORM-INST-REQUEST-ID",
        }
        self.mod.fetch_source_instance = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("source instance should not be fetched"))
        self.mod.hydrate_formal_payload(payload)
        self.assertNotIn("processInstanceId", payload)

    def test_direct_payload_with_process_instance_id_does_not_fetch_source_instance(self):
        payload = {
            "mode": "formal",
            "requestId": "formal-direct-process-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "processInstanceId": "8c69ea88-fe65-4852-90a5-7a3f4f2138a6",
            "documentTitle": "Direct process title",
            "bodyText": "Direct process body",
        }
        self.mod.fetch_source_instance = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("source instance should not be fetched"))
        self.mod.hydrate_formal_payload(payload)
        self.assertEqual(payload["processInstanceId"], "8c69ea88-fe65-4852-90a5-7a3f4f2138a6")
        self.assertEqual(payload["documentTitle"], "Direct process title")
        self.assertEqual(payload["bodyText"], "Direct process body")

    def test_failure_result_contains_safe_payload_diagnostics(self):
        payload = {
            "mode": "formal",
            "requestId": "formal-diagnostics-001",
            "流程实例ID": "8c69ea88-fe65-4852-90a5-7a3f4f2138a6",
            "正文": "diagnostic body should not be echoed",
        }
        context = FakeContext({})
        result = self.mod.handle_failure(
            context,
            payload,
            "formal-diagnostics-001",
            self.mod.ReviewError("MISSING_FIELD", "Missing required field: sourceFormInstId or processInstanceId"),
        )
        diagnostics = result["payloadDiagnostics"]
        self.assertIn("流程实例ID", diagnostics["payloadKeys"])
        self.assertTrue(diagnostics["hasProcessIdAlias"])
        self.assertFalse(diagnostics["hasProcessInstanceId"])
        self.assertNotIn("diagnostic body should not be echoed", json.dumps(diagnostics, ensure_ascii=False))
        self.assertTrue(context.errors)
        self.assertIn("formal-diagnostics-001", context.errors[-1])

    def test_failure_logs_openapi_attempt_diagnostics(self):
        payload = {
            "mode": "formal",
            "requestId": "formal-openapi-diagnostics-001",
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-DIAG-001",
            "_restartAttempts": [
                {
                    "stage": "updateSourceRecord",
                    "method": "PUT",
                    "url": "https://api.dingtalk.com/v2.0/yida/forms/instances",
                    "statusCode": 403,
                    "responsePreview": "Forbidden.AccessDenied",
                }
            ],
        }
        context = FakeContext({})
        result = self.mod.handle_failure(
            context,
            payload,
            "formal-openapi-diagnostics-001",
            self.mod.ReviewError("DINGTALK_YIDA_OPENAPI_HTTP_ERROR", "updateSourceRecord PUT HTTP 403"),
        )
        self.assertTrue(
            any(item.get("stage") == "updateSourceRecord" for item in result["restartAttempts"])
        )
        self.assertIn("updateSourceRecord", context.errors[-1])
        self.assertIn("Forbidden.AccessDenied", context.errors[-1])

    def test_current_task_context_separates_task_and_activity_ids(self):
        data = {
            "result": {
                "data": {
                    "tasks": [
                        {
                            "id": "TASK-NORMAL-001",
                            "activityId": "node_normal_review",
                            "taskName": "人工审核",
                            "status": "RUNNING",
                        },
                        {
                            "taskId": "TASK-AI-002",
                            "activityId": "node_ai_auto_review",
                            "taskName": "AI自动审查",
                            "taskStatus": "RUNNING",
                        },
                    ]
                }
            }
        }
        context = self.mod.extract_current_task_context(data)
        self.assertEqual(context["taskId"], "TASK-AI-002")
        self.assertEqual(context["activityId"], "node_ai_auto_review")
        self.assertEqual(self.mod.extract_current_task_id(data), "TASK-AI-002")

    def test_formal_hydrates_runtime_context_from_source_form_instance(self):
        fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]
        calls = []

        def fake_yida_get(app_type, path, params):
            calls.append(path)
            if "/v1/form/getFormDataById.json" in path:
                return {
                    "success": True,
                    "result": {
                        "formInstId": "FINST-RUNTIME-001",
                        "formData": {
                            fields["documentTitle"]: "Runtime context test",
                            fields["summary"]: "Runtime",
                            fields["bodyRichText"]: [{"type": "paragraph", "children": [{"text": "body"}]}],
                            fields["documentNo"]: "XW-RUNTIME-001",
                        },
                    },
                }
            return {
                "success": True,
                "result": {
                    "data": [
                        {
                            "processInstanceId": "PROC-RUNTIME-001",
                            "formInstId": "FINST-RUNTIME-001",
                            "tasks": [
                                {
                                    "id": "TASK-RUNTIME-001",
                                    "activityId": "node_runtime_ai_review",
                                    "taskName": "AI自动审查",
                                    "status": "RUNNING",
                                }
                            ],
                        }
                    ]
                },
            }

        self.mod.yida_get = fake_yida_get
        payload = {
            "mode": "formal",
            "requestId": "formal-runtime-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-RUNTIME-001",
            "documentType": "璇风ず",
        }
        self.mod.hydrate_formal_payload(payload)
        self.assertEqual(payload["processInstanceId"], "PROC-RUNTIME-001")
        self.assertEqual(payload["taskId"], "TASK-RUNTIME-001")
        self.assertEqual(payload["currentActivityId"], "node_runtime_ai_review")
        self.assertTrue(any("/v1/process/getInstances.json" in path for path in calls))

    def test_formal_hydrates_runtime_context_when_trigger_fields_present_but_task_missing(self):
        fields = self.mod.FORM_SOURCE_FIELDS[self.mod.NOTICE_FORM_UUID]
        calls = []

        def fake_yida_get(app_type, path, params):
            calls.append(path)
            if "/v1/form/getFormDataById.json" in path:
                return {
                    "success": True,
                    "result": {
                        "formInstId": "FINST-NOTICE-RUNTIME",
                        "formData": {
                            fields["documentTitle"]: "已传标题时仍补运行态",
                            fields["summary"]: "摘要",
                            fields["bodyRichText"]: [{"type": "paragraph", "children": [{"text": "正文"}]}],
                            fields["documentNo"]: "XW-N-RUNTIME",
                        },
                    },
                }
            return {
                "success": True,
                "result": {
                    "data": [
                        {
                            "processInstanceId": "PROC-NOTICE-RUNTIME",
                            "formInstId": "FINST-NOTICE-RUNTIME",
                            "taskList": [
                                {
                                    "taskId": "TASK-NOTICE-RUNTIME",
                                    "activityId": "node_notice_ai_review",
                                    "taskName": "AI自动审查",
                                    "taskStatus": "RUNNING",
                                }
                            ],
                        }
                    ]
                },
            }

        self.mod.yida_get = fake_yida_get
        payload = {
            "mode": "formal",
            "requestId": "formal-runtime-task-missing-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.NOTICE_FORM_UUID,
            "sourceFormInstId": "FINST-NOTICE-RUNTIME",
            "documentType": "通知",
            "documentTitle": "已传标题时仍补运行态",
            "summary": "摘要",
            "bodyText": "正文",
            "documentNo": "XW-N-RUNTIME",
            "triggerUserId": "trigger001",
            "notifyDrafterUserId": "drafter001",
            "notifyReviewerUserIds": ["reviewer001"],
            "formDetailUrl": "https://example.com/detail",
        }
        self.mod.hydrate_formal_payload(payload)
        self.assertNotIn("processInstanceId", payload)
        self.assertNotIn("taskId", payload)
        self.assertNotIn("currentActivityId", payload)
        self.assertEqual(calls, [])

    def test_formal_missing_body_fails_before_ai(self):
        old_write_enabled = os.environ.get("YIDA_WRITE_ENABLED")
        os.environ["YIDA_WRITE_ENABLED"] = "false"
        fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]

        def fake_yida_get(app_type, path, params):
            return {
                "success": True,
                "result": {
                    "formInstId": "FINST-EMPTY",
                    "formData": {
                        fields["documentTitle"]: "缺正文的请示",
                        fields["summary"]: "缺正文",
                        fields["bodyRichText"]: [],
                        fields["documentNo"]: "XW-EMPTY",
                    },
                },
            }

        def fail_ai(_input_text, **kwargs):
            raise AssertionError("AI should not be called when formal body is missing")

        try:
            self.mod.yida_get = fake_yida_get
            self.mod.call_dingtalk_ai = fail_ai
            payload = {
                "mode": "formal",
                "requestId": "formal-missing-body-001",
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-EMPTY",
                "documentType": "请示",
                "triggerUserId": "user001",
                "runMode": "sync",
            }
            result = self.mod.main(FakeContext({"body": json.dumps(payload, ensure_ascii=False)}))
            self.assertFalse(result["success"])
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["reviewConclusion"], "待确认")
            self.assertEqual(result["routeDecision"], "manual_review")
            self.assertIn("Document title or body text is missing", result["errorMessage"])
        finally:
            if old_write_enabled is None:
                os.environ.pop("YIDA_WRITE_ENABLED", None)
            else:
                os.environ["YIDA_WRITE_ENABLED"] = old_write_enabled

    def test_trial_defaults_to_background_accepted(self):
        calls = []
        self.mod.start_background_review = lambda payload, review_count, return_modify_count: calls.append((payload, review_count, return_modify_count))
        self.mod.prepare_trial_review_receipt = lambda payload, review_count: {
            "startReview": True,
            "recordId": "FINST-TRIAL-RECEIPT",
        }
        payload = {
            "mode": "trial",
            "requestId": "trial-background-001",
            "appType": "APP_HL6JOAPZ663QR164WQNM",
            "documentType": "请示",
            "documentTitle": "测试",
            "bodyText": "测试正文",
            "triggerUserId": "user001",
        }
        context = FakeContext({"body": json.dumps(payload, ensure_ascii=False)})
        result = self.mod.main(context)
        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(result["requestId"], "trial-background-001")
        self.assertEqual(result["recordId"], "FINST-TRIAL-RECEIPT")
        self.assertEqual(calls[0][1], 1)

    def test_trial_receipt_first_request_creates_processing_record(self):
        calls = []
        self.mod.find_existing_trial_review_record = lambda payload: None
        self.mod.create_review_record = lambda payload, parsed, now_ms, status, review_count: (
            calls.append((status, parsed, now_ms, review_count)) or "FINST-TRIAL-001"
        )
        payload = {
            "mode": "trial",
            "requestId": "trial-receipt-001",
            "documentTitle": "首次试审",
        }

        receipt = self.mod.prepare_trial_review_receipt(payload, 1, now_ms=1719705600000)

        self.assertTrue(receipt["startReview"])
        self.assertEqual(receipt["recordId"], "FINST-TRIAL-001")
        self.assertEqual(payload["_trialReviewRecordId"], "FINST-TRIAL-001")
        self.assertEqual(calls[0][0], "审查中")

    def test_trial_receipt_lookup_uses_dingtalk_openapi_without_web_login(self):
        fields = self.mod.REVIEW_RECORD_FIELDS
        captured = {}

        self.mod.yida_get = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("trial receipt lookup must not call the Yida web-login API")
        )
        self.mod.dingtalk_yida_write_openapi_context = lambda payload: (
            self.mod.APP_TYPE_DEFAULT,
            "review-record-user",
            "system-token",
            "access-token",
        )

        def fake_search(
            payload,
            app_type,
            user_id,
            system_token,
            access_token,
            search_field_json,
            action,
        ):
            captured["searchPayload"] = dict(payload)
            captured["searchFieldJson"] = json.loads(search_field_json)
            captured["searchAction"] = action
            return {"result": ["FINST-TRIAL-OPENAPI"]}

        def fake_batch_fetch(
            payload,
            form_uuid,
            form_instance_ids,
            app_type,
            user_id,
            system_token,
            access_token,
            action,
        ):
            captured["fetchPayload"] = dict(payload)
            captured["formUuid"] = form_uuid
            captured["formInstanceIds"] = list(form_instance_ids)
            captured["fetchAction"] = action
            return {
                "result": [
                    {
                        "formInstanceId": "FINST-TRIAL-OPENAPI",
                        "modifiedTime": 1719705600000,
                        "instanceValue": json.dumps({
                            fields["sourceInstanceId"]: "trial-openapi-001",
                            fields["reviewStatus"]: "审查中",
                            fields["reviewTime"]: 1719705600000,
                        }, ensure_ascii=False),
                    },
                ],
            }

        self.mod.fetch_dingtalk_yida_form_instance_ids_by_search = fake_search
        self.mod.fetch_dingtalk_yida_form_instances_by_ids = fake_batch_fetch

        record = self.mod.find_existing_trial_review_record({
            "mode": "trial",
            "requestId": "trial-openapi-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "triggerUserId": "review-record-user",
        })

        self.assertEqual(record["formInstId"], "FINST-TRIAL-OPENAPI")
        self.assertEqual(
            record["formData"][fields["sourceInstanceId"]],
            "trial-openapi-001",
        )
        self.assertEqual(
            captured["searchPayload"]["sourceFormUuid"],
            self.mod.REVIEW_RECORD_FORM_UUID,
        )
        self.assertEqual(captured["formUuid"], self.mod.REVIEW_RECORD_FORM_UUID)
        self.assertEqual(captured["formInstanceIds"], ["FINST-TRIAL-OPENAPI"])
        self.assertEqual(captured["searchAction"], "queryTrialReviewRecordIds")
        self.assertEqual(captured["fetchAction"], "queryTrialReviewRecords")

    def test_trial_receipt_lookup_skips_detail_query_when_no_record_id_matches(self):
        self.mod.dingtalk_yida_write_openapi_context = lambda payload: (
            self.mod.APP_TYPE_DEFAULT,
            "review-record-user",
            "system-token",
            "access-token",
        )
        self.mod.fetch_dingtalk_yida_form_instance_ids_by_search = (
            lambda *args, **kwargs: {"result": []}
        )
        self.mod.fetch_dingtalk_yida_form_instances_by_ids = lambda *args, **kwargs: (
            (_ for _ in ()).throw(AssertionError("empty id result must not trigger detail query"))
        )

        record = self.mod.find_existing_trial_review_record({
            "mode": "trial",
            "requestId": "trial-openapi-empty",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "triggerUserId": "review-record-user",
        })

        self.assertIsNone(record)

    def test_trial_receipt_duplicate_within_lease_returns_existing_accepted(self):
        fields = self.mod.REVIEW_RECORD_FIELDS
        self.mod.find_existing_trial_review_record = lambda payload: {
            "formInstId": "FINST-TRIAL-001",
            "formData": {
                fields["sourceInstanceId"]: "trial-receipt-001",
                fields["reviewStatus"]: "审查中",
                fields["reviewTime"]: 1719705599000,
            },
        }
        self.mod.create_review_record = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("duplicate request must not create a second record")
        )
        self.mod.update_trial_review_record = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("fresh lease must not update the record")
        )

        receipt = self.mod.prepare_trial_review_receipt({
            "mode": "trial",
            "requestId": "trial-receipt-001",
        }, 1, now_ms=1719705600000)

        self.assertFalse(receipt["startReview"])
        self.assertEqual(receipt["response"]["status"], "accepted")
        self.assertEqual(receipt["response"]["recordId"], "FINST-TRIAL-001")

    def test_trial_receipt_terminal_record_returns_existing_result(self):
        fields = self.mod.REVIEW_RECORD_FIELDS
        self.mod.find_existing_trial_review_record = lambda payload: {
            "formInstId": "FINST-TRIAL-DONE",
            "formData": {
                fields["sourceInstanceId"]: "trial-receipt-done",
                fields["reviewStatus"]: "审查完成",
                fields["reviewConclusion"]: "通过",
                fields["riskSummary"]: "未发现风险",
                fields["redCount"]: 0,
                fields["yellowCount"]: 0,
                fields["blueCount"]: 0,
            },
        }

        receipt = self.mod.prepare_trial_review_receipt({
            "mode": "trial",
            "requestId": "trial-receipt-done",
        }, 1, now_ms=1719705600000)

        self.assertFalse(receipt["startReview"])
        self.assertTrue(receipt["response"]["success"])
        self.assertEqual(receipt["response"]["status"], "completed")
        self.assertEqual(receipt["response"]["recordId"], "FINST-TRIAL-DONE")

    def test_trial_receipt_failed_terminal_record_returns_existing_failure(self):
        fields = self.mod.REVIEW_RECORD_FIELDS
        self.mod.find_existing_trial_review_record = lambda payload: {
            "formInstId": "FINST-TRIAL-FAILED",
            "formData": {
                fields["sourceInstanceId"]: "trial-receipt-failed",
                fields["reviewStatus"]: "审查失败",
                fields["reviewConclusion"]: "待确认",
                fields["riskSummary"]: "AI 服务失败",
                fields["redCount"]: 0,
                fields["yellowCount"]: 0,
                fields["blueCount"]: 0,
            },
        }

        receipt = self.mod.prepare_trial_review_receipt({
            "mode": "trial",
            "requestId": "trial-receipt-failed",
        }, 1, now_ms=1719705600000)

        self.assertFalse(receipt["startReview"])
        self.assertFalse(receipt["response"]["success"])
        self.assertEqual(receipt["response"]["status"], "failed")
        self.assertEqual(receipt["response"]["recordId"], "FINST-TRIAL-FAILED")

    def test_trial_receipt_stale_lease_resumes_same_record(self):
        fields = self.mod.REVIEW_RECORD_FIELDS
        updates = []
        self.mod.find_existing_trial_review_record = lambda payload: {
            "formInstId": "FINST-TRIAL-STALE",
            "formData": {
                fields["sourceInstanceId"]: "trial-receipt-stale",
                fields["reviewStatus"]: "审查中",
                fields["reviewTime"]: 1719705600000 - self.mod.TRIAL_REVIEW_LEASE_MS - 1,
            },
        }
        self.mod.update_trial_review_record = lambda payload, record_id, form_data: updates.append(
            (record_id, form_data)
        )
        self.mod.create_review_record = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("stale lease must reuse the existing record")
        )

        receipt = self.mod.prepare_trial_review_receipt({
            "mode": "trial",
            "requestId": "trial-receipt-stale",
        }, 1, now_ms=1719705600000)

        self.assertTrue(receipt["startReview"])
        self.assertTrue(receipt["resumed"])
        self.assertEqual(receipt["recordId"], "FINST-TRIAL-STALE")
        self.assertEqual(updates[0][0], "FINST-TRIAL-STALE")
        self.assertEqual(updates[0][1][fields["reviewStatus"]], "审查中")

    def test_trial_success_updates_receipt_instead_of_creating_second_record(self):
        updates = []
        self.mod.update_trial_review_record = lambda payload, record_id, form_data: updates.append(
            (record_id, form_data)
        )
        self.mod.create_review_record = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("trial success must update the receipt")
        )
        payload = {
            "mode": "trial",
            "requestId": "trial-success-001",
            "_trialReviewRecordId": "FINST-TRIAL-001",
        }
        parsed = {
            "reviewConclusion": "通过",
            "riskSummary": "未发现风险",
            "redCount": 0,
            "yellowCount": 0,
            "blueCount": 0,
            "details": [],
            "parseSuccess": True,
        }

        result = self.mod.persist_success(payload, parsed, 1, 0)

        self.assertEqual(result["recordId"], "FINST-TRIAL-001")
        self.assertEqual(updates[0][0], "FINST-TRIAL-001")
        self.assertEqual(
            updates[0][1][self.mod.REVIEW_RECORD_FIELDS["reviewStatus"]],
            "审查完成",
        )

    def test_trial_failure_updates_receipt_instead_of_creating_second_record(self):
        updates = []
        self.mod.update_trial_review_record = lambda payload, record_id, form_data: updates.append(
            (record_id, form_data)
        )
        self.mod.create_review_record = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("trial failure must update the receipt")
        )
        payload = {
            "mode": "trial",
            "requestId": "trial-failed-001",
            "_trialReviewRecordId": "FINST-TRIAL-FAILED",
            "_sourceDiagnostics": {
                "jsonError": {
                    "message": "Extra data",
                    "line": 7,
                    "column": 3,
                    "position": 211,
                    "responseChars": 480,
                    "likelyTruncated": False,
                },
            },
        }

        result = self.mod.handle_failure(
            FakeContext({"body": "{}"}),
            payload,
            "trial-failed-001",
            self.mod.ReviewError("AI_PARSE_FAILED", "AI返回的JSON语法不合法"),
        )

        self.assertFalse(result["success"])
        self.assertEqual(result["recordId"], "FINST-TRIAL-FAILED")
        self.assertEqual(
            updates[0][1][self.mod.REVIEW_RECORD_FIELDS["reviewStatus"]],
            "审查失败",
        )
        risk_summary = updates[0][1][self.mod.REVIEW_RECORD_FIELDS["riskSummary"]]
        self.assertIn("Extra data", risk_summary)
        self.assertIn("line=7", risk_summary)
        self.assertIn("column=3", risk_summary)

    def test_formal_processing_writeback_failure_prevents_background(self):
        calls = []
        self.mod.start_background_review = lambda payload, review_count, return_modify_count: calls.append((payload, review_count, return_modify_count))
        self.mod.update_source_record = lambda *args, **kwargs: (_ for _ in ()).throw(self.mod.ReviewError("YIDA_WRITE_FAILED", "update source record failed: 302 LOGIN FAILED"))
        payload = {
            "mode": "formal",
            "requestId": "formal-processing-warning-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-PROCESSING-WARN",
            "processInstanceId": "PROC-PROCESSING-WARN",
            "documentType": "璇风ず",
            "documentTitle": "Processing warning",
            "bodyText": "Body",
            "runMode": "background",
        }
        result = self.mod.main(FakeContext({"body": json.dumps(payload, ensure_ascii=False)}))
        self.assertFalse(result["success"])
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["errorCode"], "FORMAL_RESET_FAILED")
        self.assertEqual(len(calls), 0)
        self.assertIn("processing writeback skipped", result["warnings"][0])
        self.assertIn("302 LOGIN FAILED", result["warnings"][0])

    def test_submit_success_formal_defaults_to_background_without_explicit_run_mode(self):
        calls = []
        self.mod.start_background_review = lambda payload, review_count, return_modify_count: calls.append((payload, review_count, return_modify_count))
        self.mod.safe_mark_formal_processing = lambda payload, review_count: ""
        self.mod.call_dingtalk_ai = lambda _input_text, **kwargs: (_ for _ in ()).throw(AssertionError("submit_success must not call AI synchronously"))
        payload = {
            "mode": "formal",
            "requestId": "formal-submit-success-background-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SUBMIT-SUCCESS-001",
            "documentType": "璇风ず",
            "documentTitle": "Submit success should be background",
            "bodyText": "Body",
            "reviewTrigger": "submit_success",
        }
        result = self.mod.main(FakeContext({"body": json.dumps(payload, ensure_ascii=False)}))
        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(result["backgroundMode"], True)
        self.assertEqual(len(calls), 1)

    def test_process_connector_formal_defaults_to_background_after_reset(self):
        background_calls = []
        reset_calls = []
        self.mod.start_background_review = lambda payload, review_count, return_modify_count: background_calls.append((payload, review_count, return_modify_count))
        self.mod.safe_mark_formal_processing = lambda payload, review_count: reset_calls.append((payload, review_count)) or ""
        self.mod.call_dingtalk_ai = lambda _input_text, **kwargs: (_ for _ in ()).throw(AssertionError("process connector must not call AI synchronously"))
        payload = {
            "mode": "formal",
            "requestId": "formal-process-connector-background-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-PROCESS-CONNECTOR-BG-001",
            "documentType": "请示",
            "documentTitle": "Process connector should reset first",
            "bodyText": "Body",
            "triggerSource": "yida_process_connector",
        }
        result = self.mod.main(FakeContext({"body": json.dumps(payload, ensure_ascii=False)}))
        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "accepted")
        self.assertTrue(result["backgroundMode"])
        self.assertEqual(len(reset_calls), 1)
        self.assertEqual(len(background_calls), 1)

    def test_process_connector_formal_honors_explicit_background_run_mode(self):
        calls = []
        reset_calls = []
        self.mod.start_background_review = lambda payload, review_count, return_modify_count: calls.append((payload, review_count, return_modify_count))
        self.mod.safe_mark_formal_processing = lambda payload, review_count: reset_calls.append((payload, review_count)) or ""
        self.mod.call_dingtalk_ai = lambda _input_text, **kwargs: (_ for _ in ()).throw(AssertionError("explicit background must not call AI synchronously"))
        payload = {
            "mode": "formal",
            "requestId": "formal-process-connector-background-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-PROCESS-CONNECTOR-BG-001",
            "documentType": "请示",
            "documentTitle": "Process connector can stay background",
            "bodyText": "Body",
            "triggerSource": "yida_process_connector",
            "runMode": "background",
        }
        result = self.mod.main(FakeContext({"body": json.dumps(payload, ensure_ascii=False)}))
        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(result["backgroundMode"], True)
        self.assertEqual(len(reset_calls), 1)
        self.assertEqual(len(calls), 1)

    def test_process_connector_formal_ignores_explicit_sync_to_avoid_timeout(self):
        calls = []
        self.mod.start_background_review = lambda payload, review_count, return_modify_count: calls.append((payload, review_count, return_modify_count))
        self.mod.safe_mark_formal_processing = lambda payload, review_count: ""
        self.mod.call_dingtalk_ai = lambda _input_text, **kwargs: (_ for _ in ()).throw(AssertionError("process connector sync must be forced to background"))
        payload = {
            "mode": "formal",
            "requestId": "formal-process-connector-sync-ignored-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-PROCESS-CONNECTOR-SYNC-IGNORED-001",
            "documentType": "请示",
            "documentTitle": "Process connector sync should be ignored",
            "bodyText": "Body",
            "triggerSource": "yida_process_connector",
            "runMode": "sync",
        }
        result = self.mod.main(FakeContext({"body": json.dumps(payload, ensure_ascii=False)}))
        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(len(calls), 1)
        self.assertIn("runMode=sync ignored", result["warnings"][0])

    def test_process_connector_reset_failure_prevents_background_review(self):
        calls = []
        self.mod.start_background_review = lambda payload, review_count, return_modify_count: calls.append((payload, review_count, return_modify_count))
        self.mod.safe_mark_formal_processing = lambda payload, review_count: "processing writeback skipped: 302 LOGIN FAILED"
        self.mod.call_dingtalk_ai = lambda _input_text, **kwargs: (_ for _ in ()).throw(AssertionError("reset failure must not call AI synchronously"))
        payload = {
            "mode": "formal",
            "requestId": "formal-process-connector-reset-failed-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-PROCESS-CONNECTOR-RESET-FAILED-001",
            "documentType": "请示",
            "documentTitle": "Process connector reset should fail closed",
            "bodyText": "Body",
            "triggerSource": "yida_process_connector",
        }
        result = self.mod.main(FakeContext({"body": json.dumps(payload, ensure_ascii=False)}))
        self.assertFalse(result["success"])
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["errorCode"], "FORMAL_RESET_FAILED")
        self.assertEqual(len(calls), 0)

    def test_process_connector_reset_verify_failure_prevents_background_review(self):
        calls = []
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        self.mod.start_background_review = lambda payload, review_count, return_modify_count: calls.append((payload, review_count, return_modify_count))
        self.mod.update_source_record = lambda *args, **kwargs: None
        self.mod.call_dingtalk_ai = lambda _input_text, **kwargs: (_ for _ in ()).throw(AssertionError("verify failure must not call AI synchronously"))
        self.mod.fetch_dingtalk_yida_form_instance_by_id = lambda payload, form_inst_id: {
            "success": True,
            "result": {
                "data": {
                    "formInstId": form_inst_id,
                    "formData": {
                        fields["status"]: "审查完成",
                        fields["reviewCount"]: 1,
                        fields["conclusion"]: "建议退回修改",
                        fields["riskSummary"]: "上一轮摘要",
                        fields["redCount"]: 1,
                        fields["yellowCount"]: 0,
                        fields["blueCount"]: 0,
                        fields["reviewTime"]: 1780000000000,
                        fields["recordId"]: "REC-OLD",
                        fields["detailTable"]: [{"rowId": "ROW-OLD"}],
                    },
                },
            },
        }
        payload = {
            "mode": "formal",
            "requestId": "formal-process-connector-reset-verify-failed-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-PROCESS-CONNECTOR-VERIFY-FAILED",
            "documentType": "请示",
            "documentTitle": "Process connector reset verify should fail closed",
            "bodyText": "Body",
            "triggerSource": "yida_process_connector",
            "aiReviewCount": 1,
        }
        context = FakeContext({"body": json.dumps(payload, ensure_ascii=False)})
        result = self.mod.main(context)
        self.assertFalse(result["success"])
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["errorCode"], "FORMAL_RESET_VERIFY_FAILED")
        self.assertEqual(len(calls), 0)
        self.assertTrue(any('"code": "formal_reset_api_done"' in item for item in context.logs))
        self.assertTrue(any('"code": "formal_reset_verify_failed"' in item for item in context.errors))
        self.assertIn("resetDiagnostics", result)

    def test_process_connector_reset_verify_success_starts_background_review(self):
        calls = []
        captured = {}
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]

        def fake_update_source_record(payload, form_data, ignore_empty=True):
            captured["form_data"] = form_data
            captured["ignore_empty"] = ignore_empty

        self.mod.start_background_review = lambda payload, review_count, return_modify_count: calls.append((payload, review_count, return_modify_count))
        self.mod.update_source_record = fake_update_source_record
        self.mod.call_dingtalk_ai = lambda _input_text, **kwargs: (_ for _ in ()).throw(AssertionError("process connector must not call AI synchronously"))
        self.mod.fetch_dingtalk_yida_form_instance_by_id = lambda payload, form_inst_id: {
            "success": True,
            "result": {
                "data": {
                    "formInstId": form_inst_id,
                    "formData": {
                        fields["status"]: "审查中",
                        fields["reviewCount"]: 2,
                        fields["conclusion"]: "",
                        fields["riskSummary"]: "",
                        fields["redCount"]: 0,
                        fields["yellowCount"]: 0,
                        fields["blueCount"]: 0,
                        fields["reviewTime"]: "",
                        fields["recordId"]: "",
                        fields["detailTable"]: [],
                    },
                },
            },
        }
        payload = {
            "mode": "formal",
            "requestId": "formal-process-connector-reset-verify-ok-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-PROCESS-CONNECTOR-VERIFY-OK",
            "documentType": "请示",
            "documentTitle": "Process connector reset verify should pass",
            "bodyText": "Body",
            "triggerSource": "yida_process_connector",
            "aiReviewCount": 1,
        }
        context = FakeContext({"body": json.dumps(payload, ensure_ascii=False)})
        result = self.mod.main(context)
        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1], 2)
        self.assertFalse(captured["ignore_empty"])
        self.assertEqual(captured["form_data"][fields["reviewCount"]], 2)
        self.assertTrue(any('"code": "formal_reset_done"' in item for item in context.logs))
        self.assertFalse(context.errors)

    def test_submit_success_formal_honors_explicit_sync_run_mode(self):
        background_calls = []
        ai_calls = []
        self.mod.start_background_review = lambda payload, review_count, return_modify_count: background_calls.append((payload, review_count, return_modify_count))
        self.mod.safe_mark_formal_processing = lambda payload, review_count: ""
        self.mod.call_dingtalk_ai = lambda _input_text, **kwargs: ai_calls.append(_input_text) or (
            "【审查结论】\n通过\n\n"
            "【风险摘要】\n无明显风险。\n\n"
            "【风险统计】\n红色风险：0项\n黄色预警：0项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
        )
        self.mod.persist_success = lambda payload, parsed, review_count, return_modify_count: {
            "success": True,
            "status": "completed",
            "routeDecision": "pass_to_review",
            "reviewConclusion": parsed["reviewConclusion"],
            "warnings": [],
        }
        payload = {
            "mode": "formal",
            "requestId": "formal-submit-success-sync-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SUBMIT-SUCCESS-SYNC-001",
            "documentType": "璇风ず",
            "documentTitle": "Submit success should honor sync",
            "bodyText": "Body",
            "reviewTrigger": "submit_success",
            "runMode": "sync",
        }
        result = self.mod.main(FakeContext({"body": json.dumps(payload, ensure_ascii=False)}))
        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["routeDecision"], "pass_to_review")
        self.assertEqual(len(background_calls), 0)
        self.assertEqual(len(ai_calls), 1)

    def test_formal_allows_source_instance_without_trigger_user(self):
        old_write_enabled = os.environ.get("YIDA_WRITE_ENABLED")
        os.environ["YIDA_WRITE_ENABLED"] = "false"
        fields = self.mod.FORM_SOURCE_FIELDS[self.mod.NOTICE_FORM_UUID]

        def fake_yida_get(app_type, path, params):
            return {
                "success": True,
                "result": {
                    "formInstId": "FINST-NOTICE-001",
                    "formData": {
                        fields["documentTitle"]: "关于测试事项的通知",
                        fields["summary"]: "测试通知",
                        fields["bodyRichText"]: [{"type": "paragraph", "children": [{"text": "请按要求完成测试。\n附件：1.测试通知附件.pdf"}]}],
                        fields["attachments"]: [{"fileName": "测试通知附件.pdf"}],
                        fields["documentNo"]: "XW-N-001",
                        fields["drafter"]: [{"userId": "drafter001"}],
                        fields["reviewer"]: [{"userId": "reviewer001"}],
                    },
                },
            }

        try:
            self.mod.yida_get = fake_yida_get
            ai_inputs = []

            def fake_call_dingtalk_ai(input_text, **kwargs):
                ai_inputs.append(input_text)
                return (
                "【审查结论】\n通过\n\n"
                "【风险摘要】\n无明显风险。\n\n"
                "【风险统计】\n红色风险：0项\n黄色预警：0项\n蓝色提示：0项\n\n"
                "【审查明细】\n"
                )

            self.mod.call_dingtalk_ai = fake_call_dingtalk_ai
            payload = {
                "mode": "formal",
                "requestId": "formal-no-trigger-001",
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.NOTICE_FORM_UUID,
                "sourceFormInstId": "FINST-NOTICE-001",
                "runMode": "sync",
            }
            result = self.mod.main(FakeContext({"body": json.dumps(payload, ensure_ascii=False)}))
            self.assertTrue(result["success"])
            self.assertEqual(result["reviewConclusion"], "通过")
            self.assertEqual(len(ai_inputs), 1)
            self.assertIn("测试通知附件.pdf", ai_inputs[0])
            self.assertIn("附件一致性审查要求", ai_inputs[0])
        finally:
            if old_write_enabled is None:
                os.environ.pop("YIDA_WRITE_ENABLED", None)
            else:
                os.environ["YIDA_WRITE_ENABLED"] = old_write_enabled

    def test_select_notify_recipients_by_route(self):
        payload = {
            "triggerUserId": "trigger001",
            "notifyDrafterUserId": "drafter001",
            "notifyReviewerUserIds": ["reviewer001", "trigger001"],
        }
        self.assertEqual(
            self.mod.select_notify_recipients(payload, "pass_to_review", False),
            ["reviewer001", "trigger001"],
        )
        self.assertEqual(
            self.mod.select_notify_recipients(payload, "return_to_drafter", False),
            ["drafter001", "trigger001"],
        )
        self.assertEqual(
            self.mod.select_notify_recipients(payload, "manual_review", True),
            ["reviewer001", "trigger001"],
        )

    def test_decide_route_only_red_risk_returns(self):
        self.assertEqual(self.mod.decide_route(0, "通过"), "pass_to_review")
        self.assertEqual(self.mod.decide_route(0, "待确认"), "pass_to_review")
        self.assertEqual(self.mod.decide_route(0, "建议退回修改"), "pass_to_review")
        self.assertEqual(self.mod.decide_route(1, "待确认"), "return_to_drafter")
        self.assertEqual(self.mod.decide_route(0, "审查失败"), "manual_review")

    def test_complete_flow_task_returns_non_pass_with_dingtalk_restart_instance(self):
        captured = {}
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        old_verify = os.environ.get("YIDA_RESTART_VERIFY_ENABLED")
        os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
        os.environ["YIDA_USER_ID"] = "query-user"
        os.environ["YIDA_RESTART_VERIFY_ENABLED"] = "false"

        def fake_http_post(url, headers=None, json_body=None, **kwargs):
            captured["url"] = url
            captured["headers"] = headers
            captured["json_body"] = json_body
            return FakeResponse(200, {"success": True})

        try:
            self.mod.get_dingtalk_access_token = lambda: "token"
            self.install_restart_context_mocks(
                process_id="PROC-RETURN-001",
                task_id="88598546039",
                current_activity_id="node_ai_review",
                user_id="approver001",
            )
            self.mod.http_post = fake_http_post
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-RETURN-001",
                "processInstanceId": "PROC-RETURN-001",
                "triggerUserId": "user001",
                "envProfile": "vpc",
            }
            warning = self.mod.complete_flow_task(payload, "return_to_drafter", "AI审查未通过，退回修改")
            self.assertEqual(warning, "")
            self.assertIn("/v2.0/yida/processes/instances/restartInstance", captured["url"])
            self.assertEqual(captured["headers"]["x-acs-dingtalk-access-token"], "token")
            self.assertEqual(set(captured["json_body"].keys()), {
                "appType",
                "systemToken",
                "userId",
                "procInstanceId",
                "taskId",
                "currentActivityId",
                "remark",
                "formUuid",
                "targetActivityId",
                "envProfile",
            })
            self.assertEqual(captured["json_body"]["taskId"], "88598546039")
            self.assertEqual(captured["json_body"]["procInstanceId"], "PROC-RETURN-001")
            self.assertNotIn("processInstanceId", captured["json_body"])
            self.assertEqual(captured["json_body"]["currentActivityId"], "node_ai_review")
            self.assertEqual(captured["json_body"]["userId"], "approver001")
            self.assertEqual(captured["json_body"]["systemToken"], "system-token")
            self.assertEqual(captured["json_body"]["formUuid"], self.mod.REQUEST_FORM_UUID)
            self.assertEqual(captured["json_body"]["targetActivityId"], "sid-restartevent")
            self.assertEqual(captured["json_body"]["envProfile"], "vpc")
        finally:
            if old_system_token is None:
                os.environ.pop("YIDA_SYSTEM_TOKEN", None)
            else:
                os.environ["YIDA_SYSTEM_TOKEN"] = old_system_token
            restore_env("YIDA_USER_ID", old_user_id)
            if old_verify is None:
                os.environ.pop("YIDA_RESTART_VERIFY_ENABLED", None)
            else:
                os.environ["YIDA_RESTART_VERIFY_ENABLED"] = old_verify

    def test_return_flow_task_requires_current_activity_by_default(self):
        self.mod.fetch_dingtalk_yida_process_instance = lambda *args, **kwargs: {"processInstanceId": "PROC-RETURN-BRANCH"}
        self.mod.fetch_dingtalk_yida_operation_records = lambda *args, **kwargs: {"result": []}
        warning = self.mod.complete_flow_task({
            "processInstanceId": "PROC-RETURN-BRANCH",
            "triggerUserId": "query-user",
        }, "return_to_drafter", "退回修改")
        self.assertIn("taskId/processInstanceId missing", warning)

    def test_return_flow_task_does_not_use_process_info_partial_task_context(self):
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "query-user"
            self.mod.get_dingtalk_access_token = lambda: "access-token"

            def fake_fetch_process_instance(payload, process_instance_id):
                return {
                    "processInstanceId": "PROC-PARTIAL",
                    "formUuid": self.mod.REQUEST_FORM_UUID,
                    "formInstId": "FINST-PARTIAL",
                    "taskList": [
                        {
                            "taskId": "TASK-PARTIAL",
                            "taskStatus": "RUNNING",
                        }
                    ],
                }

            self.mod.fetch_dingtalk_yida_process_instance = fake_fetch_process_instance
            self.mod.fetch_dingtalk_yida_operation_records = lambda *args, **kwargs: {"result": []}
            self.mod.http_post = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("restartInstance must not be called"))
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-PARTIAL",
                "processInstanceId": "PROC-PARTIAL",
                "triggerUserId": "query-user",
            }
            warning = self.mod.complete_flow_task(payload, "return_to_drafter", "return")
            self.assertIn("taskId/processInstanceId missing", warning)
            self.assertNotEqual(payload.get("taskId"), "TASK-PARTIAL")
            self.assertTrue(any(
                item.get("reason") == "no current task in operationRecords"
                for item in payload.get("_restartAttempts") or []
            ))
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)

    def test_return_flow_task_resolves_real_process_id_by_source_form_instance(self):
        captured = {}
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        old_verify = os.environ.get("YIDA_RESTART_VERIFY_ENABLED")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "query-user"
            os.environ["YIDA_RESTART_VERIFY_ENABLED"] = "false"
            self.mod.get_dingtalk_access_token = lambda: "access-token"

            def fake_fetch_process_instance(payload, process_instance_id):
                return {
                    "processInstanceId": process_instance_id,
                    "formUuid": self.mod.REQUEST_FORM_UUID,
                    "formInstId": "FINST-SOURCE-REAL",
                }

            def fake_operation_records(payload, process_instance_id, query_user_id, system_token, access_token):
                if process_instance_id == "PROC-WRONG":
                    return {"result": []}
                self.assertEqual(process_instance_id, "PROC-REAL")
                return {
                    "result": [
                        {
                            "type": "TODO",
                            "actionExt": "doing",
                            "processInstanceId": "PROC-REAL",
                            "taskId": "TASK-REAL",
                            "activityId": "node_ai_review",
                            "executorId": "approver-real",
                        }
                    ]
                }

            self.mod.fetch_dingtalk_yida_process_instance = fake_fetch_process_instance
            self.mod.fetch_dingtalk_yida_operation_records = fake_operation_records
            self.mod.fetch_dingtalk_yida_form_instance_ids_by_search = lambda *args, **kwargs: {"data": ["FINST-SOURCE-REAL"]}
            self.mod.fetch_dingtalk_yida_process_instance_ids = lambda *args, **kwargs: {"data": ["PROC-REAL"]}

            def fake_http_post(url, headers=None, json_body=None, **kwargs):
                captured["url"] = url
                captured["json_body"] = json_body
                return FakeResponse(200, {"success": True})

            self.mod.http_post = fake_http_post
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-SOURCE-REAL",
                "processInstanceId": "PROC-WRONG",
                "triggerUserId": "query-user",
            }
            warning = self.mod.complete_flow_task(payload, "return_to_drafter", "return")
            self.assertEqual(warning, "")
            self.assertEqual(captured["json_body"]["procInstanceId"], "PROC-REAL")
            self.assertEqual(captured["json_body"]["taskId"], "TASK-REAL")
            self.assertEqual(captured["json_body"]["currentActivityId"], "node_ai_review")
            self.assertEqual(captured["json_body"]["userId"], "approver-real")
            self.assertTrue(any(
                item.get("stage") == "processContextRejected"
                for item in payload.get("_restartAttempts") or []
            ))
            self.assertTrue(any(
                item.get("stage") == "idDiagnosticsAfterFlowAction"
                for item in payload.get("_restartAttempts") or []
            ))
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)
            restore_env("YIDA_RESTART_VERIFY_ENABLED", old_verify)

    def test_flow_id_diagnostics_uses_declared_url_procinsid_source(self):
        payload = {
            "sourceFormInstId": "",
            "processInstanceId": "PROC-URL-001",
            "processInstanceIdSource": "url.procInsId",
        }
        self.mod.append_flow_id_diagnostics(payload, "before")
        self.mod.append_flow_id_diagnostics(payload, "after")
        diagnostics = [
            item for item in payload.get("_restartAttempts") or []
            if item.get("stage") == "idDiagnosticsAfterFlowAction"
        ]
        self.assertEqual(len(diagnostics), 1)
        self.assertEqual(diagnostics[0]["processInstanceIdSource"], "url.procInsId")
        self.assertTrue(diagnostics[0]["willCallProcessApi"])

    def test_return_flow_uses_request_id_procinsid_when_source_form_inst_id_is_misassigned(self):
        proc_ins_id = "9b612ac0-211d-419f-acc8-52e4a999e6d2"
        wrong_process_id = "34b477a1-0000-4000-9000-00000000473f"
        captured = {}
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        old_verify = os.environ.get("YIDA_RESTART_VERIFY_ENABLED")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "query-user"
            os.environ["YIDA_RESTART_VERIFY_ENABLED"] = "false"
            self.mod.get_dingtalk_access_token = lambda: "token"

            def fake_fetch_process_instance(payload, process_instance_id):
                if process_instance_id != proc_ins_id:
                    raise AssertionError("wrong process id queried: {}".format(process_instance_id))
                return {
                    "processInstanceId": proc_ins_id,
                    "formUuid": self.mod.REQUEST_FORM_UUID,
                    "formInstId": "FINST-ACTUAL-001",
                }

            def fake_operation_records(payload, process_instance_id, user_id, system_token, access_token):
                self.assertEqual(process_instance_id, proc_ins_id)
                return {
                    "result": [
                        {
                            "type": "NEW_PROCESS",
                            "processInstanceId": proc_ins_id,
                            "activityId": "sid-restartevent",
                            "operatorUserId": "drafter001",
                        },
                        {
                            "type": "TODO",
                            "actionExt": "doing",
                            "processInstanceId": proc_ins_id,
                            "taskId": "TASK-AI-001",
                            "activityId": "node_ai_review",
                            "operatorUserId": "approver-ai-001",
                            "showName": "AI自动审查",
                        },
                    ]
                }

            def fake_http_post(url, headers=None, json_body=None, **kwargs):
                captured["url"] = url
                captured["json_body"] = json_body
                return FakeResponse(200, {"success": True})

            self.mod.fetch_dingtalk_yida_process_instance = fake_fetch_process_instance
            self.mod.fetch_dingtalk_yida_operation_records = fake_operation_records
            self.mod.http_post = fake_http_post
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": proc_ins_id,
                "processInstanceId": wrong_process_id,
                "requestId": "formal-{}-1780569168421".format(proc_ins_id),
                "triggerUserId": "5409136832758660",
            }
            warning = self.mod.complete_flow_task(payload, "return_to_drafter", "退回修改")
            self.assertEqual(warning, "")
            self.assertIn("/v2.0/yida/processes/instances/restartInstance", captured["url"])
            self.assertEqual(captured["json_body"]["procInstanceId"], proc_ins_id)
            self.assertEqual(captured["json_body"]["taskId"], "TASK-AI-001")
            self.assertEqual(captured["json_body"]["currentActivityId"], "node_ai_review")
            self.assertEqual(captured["json_body"]["userId"], "approver-ai-001")
            self.assertEqual(payload["sourceFormInstId"], "FINST-ACTUAL-001")
            self.assertEqual(payload["processInstanceIdSource"], "sourceFormInstId_equals_requestIdUuid")
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)
            restore_env("YIDA_RESTART_VERIFY_ENABLED", old_verify)

    def test_return_flow_uses_source_form_inst_id_when_it_equals_formal_request_id_uuid(self):
        proc_ins_id = "10bc9906-be31-4e57-943d-082e791e8851"
        captured = {}
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        old_verify = os.environ.get("YIDA_RESTART_VERIFY_ENABLED")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "query-user"
            os.environ["YIDA_RESTART_VERIFY_ENABLED"] = "false"
            self.mod.get_dingtalk_access_token = lambda: "token"

            def fake_fetch_process_instance(payload, process_instance_id):
                if process_instance_id != proc_ins_id:
                    raise AssertionError("wrong process id queried: {}".format(process_instance_id))
                return {
                    "processInstanceId": proc_ins_id,
                    "formUuid": self.mod.REQUEST_FORM_UUID,
                    "formInstId": "FINST-ACTUAL-010",
                }

            def fake_operation_records(payload, process_instance_id, user_id, system_token, access_token):
                self.assertEqual(process_instance_id, proc_ins_id)
                return {
                    "result": [
                        {
                            "type": "NEW_PROCESS",
                            "processInstanceId": proc_ins_id,
                            "activityId": "sid-restartevent",
                            "operatorUserId": "drafter001",
                        },
                        {
                            "type": "TODO",
                            "processInstanceId": proc_ins_id,
                            "taskId": "TASK-AI-010",
                            "activityId": "node_ai_review",
                            "operatorUserId": "approver-ai-010",
                            "operatorName": "AI reviewer",
                        },
                    ]
                }

            def fake_http_post(url, headers=None, json_body=None, **kwargs):
                captured["url"] = url
                captured["json_body"] = json_body
                return FakeResponse(200, {"success": True})

            self.mod.fetch_dingtalk_yida_process_instance = fake_fetch_process_instance
            self.mod.fetch_dingtalk_yida_operation_records = fake_operation_records
            self.mod.http_post = fake_http_post
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": proc_ins_id,
                "requestId": "formal-{}-1780570819928".format(proc_ins_id),
                "triggerUserId": "5409136832758660",
            }

            warning = self.mod.complete_flow_task(payload, "return_to_drafter", "return for revision")

            self.assertEqual(warning, "")
            self.assertIn("/v2.0/yida/processes/instances/restartInstance", captured["url"])
            self.assertEqual(captured["json_body"]["procInstanceId"], proc_ins_id)
            self.assertEqual(captured["json_body"]["taskId"], "TASK-AI-010")
            self.assertEqual(captured["json_body"]["currentActivityId"], "node_ai_review")
            self.assertEqual(captured["json_body"]["userId"], "approver-ai-010")
            self.assertEqual(payload["processInstanceId"], proc_ins_id)
            self.assertEqual(payload["processInstanceIdSource"], "sourceFormInstId_equals_requestIdUuid")
            diagnostics = [
                item for item in payload.get("_restartAttempts") or []
                if item.get("stage") == "idDiagnosticsBeforeFlowAction"
            ]
            self.assertTrue(diagnostics)
            self.assertEqual(
                diagnostics[-1]["selectedProcessInstanceIdForFlow"],
                self.mod.mask_identifier(proc_ins_id),
            )
            self.assertEqual(
                diagnostics[-1]["selectedProcessInstanceIdSource"],
                "sourceFormInstId_equals_requestIdUuid",
            )
            self.assertTrue(diagnostics[-1]["willCallProcessApi"])
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)
            restore_env("YIDA_RESTART_VERIFY_ENABLED", old_verify)

    def test_flow_id_diagnostics_compares_selected_process_id_to_source_form_inst_id(self):
        proc_ins_id = "ddc75399-e15b-45d7-8605-4bd3c371776e"
        payload = {
            "sourceFormInstId": proc_ins_id,
            "requestId": "formal-{}-1780571861259".format(proc_ins_id),
        }
        self.mod.append_flow_id_diagnostics(payload, "before")
        diagnostics = payload.get("_restartAttempts") or []
        self.assertTrue(diagnostics[-1]["processEqualsSourceFormInstId"])
        self.assertEqual(
            diagnostics[-1]["selectedProcessInstanceIdSource"],
            "sourceFormInstId_equals_requestIdUuid",
        )

    def test_authoritative_process_context_mismatch_continues_to_operation_records(self):
        proc_ins_id = "ddc75399-e15b-45d7-8605-4bd3c371776e"
        captured = {"operation_records": 0}
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        old_verify = os.environ.get("YIDA_RESTART_VERIFY_ENABLED")
        old_retry = os.environ.get("DINGTALK_YIDA_SOURCE_INSTANCE_RETRY_SECONDS")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "query-user"
            os.environ["YIDA_RESTART_VERIFY_ENABLED"] = "false"
            os.environ["DINGTALK_YIDA_SOURCE_INSTANCE_RETRY_SECONDS"] = ""
            self.mod.get_dingtalk_access_token = lambda: "token"

            def fake_http_get(url, headers=None, params=None, **kwargs):
                if "/v1.0/yida/processes/instancesInfos/{}".format(proc_ins_id) in url:
                    return FakeResponse(200, {
                        "processInstanceId": proc_ins_id,
                        "formInstId": "FINST-ACTUAL-039",
                    })
                if "/v1.0/yida/processes/operationRecords" in url:
                    captured["operation_records"] += 1
                    self.assertEqual(params["processInstanceId"], proc_ins_id)
                    return FakeResponse(200, {
                        "result": [
                            {
                                "type": "TODO",
                                "processInstanceId": proc_ins_id,
                                "taskId": "TASK-AI-039",
                                "activityId": "node_ai_review",
                                "operatorUserId": "approver-ai-039",
                                "operatorName": "AI reviewer",
                            }
                        ]
                    })
                raise AssertionError("unexpected GET {}".format(url))

            def fake_http_post(url, headers=None, json_body=None, **kwargs):
                captured["restart_url"] = url
                captured["restart_body"] = json_body
                return FakeResponse(200, {"success": True})

            self.mod.http_get = fake_http_get
            self.mod.http_post = fake_http_post
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": proc_ins_id,
                "requestId": "formal-{}-1780571861259".format(proc_ins_id),
                "triggerUserId": "5409136832758660",
            }

            warning = self.mod.complete_flow_task(payload, "return_to_drafter", "return for revision")

            self.assertEqual(warning, "")
            self.assertGreater(captured["operation_records"], 0)
            self.assertIn("/v2.0/yida/processes/instances/restartInstance", captured["restart_url"])
            self.assertEqual(captured["restart_body"]["procInstanceId"], proc_ins_id)
            self.assertEqual(captured["restart_body"]["taskId"], "TASK-AI-039")
            self.assertEqual(captured["restart_body"]["userId"], "approver-ai-039")
            mismatch = next(
                item for item in payload.get("_restartAttempts") or []
                if item.get("stage") == "processContext" and item.get("result") == "mismatch"
            )
            self.assertTrue(mismatch["continued"])
            self.assertIn("mismatchReason", mismatch)
            self.assertIn("expected", mismatch)
            self.assertIn("actual", mismatch)
            self.assertEqual(mismatch["selectedProcessInstanceIdSource"], "sourceFormInstId_equals_requestIdUuid")
            self.assertTrue(any(
                item.get("stage") == "operationRecords" and item.get("result") == "success"
                for item in payload.get("_restartAttempts") or []
            ))
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)
            restore_env("YIDA_RESTART_VERIFY_ENABLED", old_verify)
            restore_env("DINGTALK_YIDA_SOURCE_INSTANCE_RETRY_SECONDS", old_retry)

    def test_non_authoritative_process_context_mismatch_still_blocks_operation_records(self):
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "query-user"
            self.mod.get_dingtalk_access_token = lambda: "token"
            self.mod.fetch_dingtalk_yida_process_instance = lambda payload, process_instance_id: {
                "processInstanceId": process_instance_id,
                "formUuid": self.mod.REQUEST_FORM_UUID,
                "formInstId": "FINST-OTHER-001",
            }
            self.mod.fetch_dingtalk_yida_operation_records = lambda *args, **kwargs: (_ for _ in ()).throw(
                AssertionError("operationRecords must not be called for non-authoritative mismatch")
            )
            self.mod.query_official_process_instance_candidates = lambda *args, **kwargs: []
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-EXPECTED-001",
                "processInstanceId": "PROC-WRONG-001",
                "triggerUserId": "query-user",
            }

            self.mod.resolve_official_process_context(payload, True)

            mismatch = next(
                item for item in payload.get("_restartAttempts") or []
                if item.get("stage") == "processContext" and item.get("result") == "mismatch"
            )
            self.assertFalse(mismatch["continued"])
            self.assertIn("sourceFormInstId mismatch", mismatch["mismatchReason"])
            self.assertNotIn("taskId", payload)
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)

    def test_complete_flow_task_pass_uses_official_task_execute_api(self):
        captured = {}
        get_calls = []
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "user001"
            self.mod.get_dingtalk_access_token = lambda: "token"
            self.mod.yida_post = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("legacy yida_post must not be called"))
            self.mod.fetch_dingtalk_yida_process_instance = lambda *args, **kwargs: (_ for _ in ()).throw(
                AssertionError("pass action must resolve TODO from operationRecords")
            )

            def fake_http_get(url, headers=None, params=None, **kwargs):
                get_calls.append((url, params))
                self.assertIn("/v1.0/yida/processes/operationRecords", url)
                if len(get_calls) == 1:
                    return FakeResponse(200, {
                        "result": [
                            {
                                "type": "TODO",
                                "actionExt": "doing",
                                "processInstanceId": "PROC-PASS-001",
                                "taskId": "88598546039",
                                "activityId": "node_ai_review",
                                "operatorUserId": "approver-pass-001",
                                "taskUserId": "task-user-pass-001",
                                "operatorName": "AI审批人",
                            }
                        ]
                    })
                return FakeResponse(200, {
                    "result": [
                        {
                            "type": "TODO",
                            "actionExt": "doing",
                            "processInstanceId": "PROC-PASS-001",
                            "taskId": "88598546040",
                            "activityId": "node_next_review",
                            "operatorUserId": "reviewer-pass-001",
                        }
                    ]
                })

            def fake_http_request(method, url, headers=None, json_body=None, **kwargs):
                captured["method"] = method
                captured["url"] = url
                captured["headers"] = headers
                captured["json_body"] = json_body
                return FakeResponse(200, {"success": True})

            self.mod.http_get = fake_http_get
            self.mod.http_request = fake_http_request
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "processInstanceId": "PROC-PASS-001",
                "taskId": "11111111111",
                "triggerUserId": "user001",
                "flowTaskUserId": "wrong-user",
            }
            warning = self.mod.complete_flow_task(payload, "pass_to_review", "pass")
            self.assertEqual(warning, "")
            self.assertEqual(captured["method"], "POST")
            self.assertIn("/v1.0/yida/tasks/execute", captured["url"])
            self.assertEqual(captured["headers"]["x-acs-dingtalk-access-token"], "token")
            self.assertEqual(captured["json_body"]["taskId"], 88598546039)
            self.assertEqual(captured["json_body"]["processInstanceId"], "PROC-PASS-001")
            self.assertEqual(captured["json_body"]["outResult"], "AGREE")
            self.assertEqual(captured["json_body"]["userId"], "approver-pass-001")
            self.assertEqual(len(get_calls), 2)
            self.assertTrue(any(item.get("stage") == "executeTask.latest" for item in payload.get("_restartAttempts") or []))
            self.assertTrue(any(item.get("stage") == "operationRecordsAfterExecute" and item.get("flowChanged") for item in payload.get("_restartAttempts") or []))
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)

    def test_complete_flow_task_hydrates_task_before_pass_from_operation_records_when_process_info_denied(self):
        captured = {}
        get_calls = []
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "user001"
            self.mod.get_dingtalk_access_token = lambda: "token"
            self.mod.fetch_dingtalk_yida_process_instance = lambda *args, **kwargs: (_ for _ in ()).throw(
                self.mod.ReviewError("FORBIDDEN", "processInstanceInfo permission denied")
            )

            def fake_http_get(url, headers=None, params=None, **kwargs):
                get_calls.append((url, params))
                self.assertIn("/v1.0/yida/processes/operationRecords", url)
                if len(get_calls) == 1:
                    return FakeResponse(200, {
                        "result": [
                            {
                                "type": "TODO",
                                "actionExt": "doing",
                                "processInstanceId": "PROC-PASS-HYDRATE",
                                "taskId": "88598546039",
                                "activityId": "node_ai_review",
                                "operatorUserId": "approver-pass-002",
                                "operatorName": "AI自动审查人",
                            }
                        ]
                    })
                return FakeResponse(200, {
                    "result": [
                        {
                            "type": "HISTORY",
                            "action": "AGREE",
                            "processInstanceId": "PROC-PASS-HYDRATE",
                            "taskId": "88598546039",
                            "activityId": "node_ai_review",
                            "operatorUserId": "approver-pass-002",
                        }
                    ]
                })

            def fake_http_request(method, url, headers=None, json_body=None, **kwargs):
                captured["method"] = method
                captured["url"] = url
                captured["json_body"] = json_body
                return FakeResponse(200, {"success": True})

            self.mod.http_get = fake_http_get
            self.mod.http_request = fake_http_request
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "processInstanceId": "PROC-PASS-HYDRATE",
                "triggerUserId": "user001",
            }
            warning = self.mod.complete_flow_task(payload, "pass_to_review", "pass")
            self.assertEqual(warning, "")
            self.assertEqual(payload["taskId"], "88598546039")
            self.assertEqual(payload["currentActivityId"], "node_ai_review")
            self.assertEqual(payload["flowTaskUserId"], "approver-pass-002")
            self.assertIn("/v1.0/yida/tasks/execute", captured["url"])
            self.assertEqual(captured["json_body"]["taskId"], 88598546039)
            self.assertEqual(captured["json_body"]["outResult"], "AGREE")
            self.assertEqual(captured["json_body"]["userId"], "approver-pass-002")
            self.assertEqual(len(get_calls), 2)
            self.assertTrue(any(item.get("stage") == "operationRecordsAfterExecute" and item.get("flowChanged") for item in payload.get("_restartAttempts") or []))
            self.assertTrue(any(item.get("stage") == "flowChanged" and item.get("result") is True for item in payload.get("_restartAttempts") or []))
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)

    def test_return_flow_task_hydrates_task_and_activity_before_restart(self):
        captured = {}
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        old_verify = os.environ.get("YIDA_RESTART_VERIFY_ENABLED")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "query-user"
            os.environ["YIDA_RESTART_VERIFY_ENABLED"] = "false"
            self.mod.get_dingtalk_access_token = lambda: "token"

            def fake_fetch_process_instance(payload, process_instance_id):
                self.assertEqual(process_instance_id, "PROC-RETURN-HYDRATE")
                return {
                    "success": True,
                    "result": {
                        "processInstanceId": "PROC-RETURN-HYDRATE",
                        "formUuid": self.mod.REQUEST_FORM_UUID,
                        "formInstId": "FINST-RETURN-HYDRATE",
                    },
                 }

            def fake_operation_records(payload, process_instance_id, user_id, system_token, access_token):
                self.assertEqual(process_instance_id, "PROC-RETURN-HYDRATE")
                return {
                    "result": [
                        {
                            "type": "NEW_PROCESS",
                            "action": "SUBMIT",
                            "processInstanceId": "PROC-RETURN-HYDRATE",
                            "activityId": "sid-restartevent",
                            "operatorUserId": "drafter001",
                        },
                        {
                            "type": "TODO",
                            "taskType": "TODO",
                            "processInstanceId": "PROC-RETURN-HYDRATE",
                            "taskId": "88598546040",
                            "activityId": "node_ai_review",
                            "domainList": [
                                {
                                    "operatorAgentIdList": [
                                        {"userId": "approver-return-001"}
                                    ]
                                }
                            ],
                            "operatorUserId": "operator-return-001",
                        },
                    ]
                }

            def fake_http_post(url, headers=None, json_body=None, **kwargs):
                captured["url"] = url
                captured["json_body"] = json_body
                return FakeResponse(200, {"success": True})

            self.mod.fetch_dingtalk_yida_process_instance = fake_fetch_process_instance
            self.mod.fetch_dingtalk_yida_operation_records = fake_operation_records
            self.mod.http_post = fake_http_post
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-RETURN-HYDRATE",
                "processInstanceId": "PROC-RETURN-HYDRATE",
                "triggerUserId": "user001",
            }
            warning = self.mod.complete_flow_task(payload, "return_to_drafter", "return")
            self.assertEqual(warning, "")
            self.assertEqual(payload["taskId"], "88598546040")
            self.assertEqual(payload["currentActivityId"], "node_ai_review")
            self.assertEqual(payload["flowTaskUserId"], "operator-return-001")
            self.assertIn("/v2.0/yida/processes/instances/restartInstance", captured["url"])
            self.assertEqual(captured["json_body"]["taskId"], "88598546040")
            self.assertEqual(captured["json_body"]["currentActivityId"], "node_ai_review")
            self.assertEqual(captured["json_body"]["targetActivityId"], "sid-restartevent")
            self.assertEqual(captured["json_body"]["userId"], "operator-return-001")
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)
            restore_env("YIDA_RESTART_VERIFY_ENABLED", old_verify)

    def test_return_flow_task_refreshes_context_after_not_current_approver(self):
        calls = []
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        old_verify = os.environ.get("YIDA_RESTART_VERIFY_ENABLED")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "query-user"
            os.environ["YIDA_RESTART_VERIFY_ENABLED"] = "false"
            self.mod.get_dingtalk_access_token = lambda: "token"

            def fake_fetch_process_instance(payload, process_instance_id):
                return {
                    "processInstanceId": "PROC-REFRESH",
                    "formUuid": self.mod.REQUEST_FORM_UUID,
                    "formInstId": "FINST-REFRESH",
                }

            def fake_operation_records(payload, process_instance_id, user_id, system_token, access_token):
                return {
                    "result": [
                        {
                            "type": "NEW_PROCESS",
                            "action": "SUBMIT",
                            "processInstanceId": "PROC-REFRESH",
                            "activityId": "sid-restartevent",
                        },
                        {
                            "type": "TODO",
                            "taskType": "TODO",
                            "processInstanceId": "PROC-REFRESH",
                            "taskId": "TASK-FRESH",
                            "activityId": "node_ai_fresh",
                            "domainList": [{"operatorAgentIdList": [{"userId": "approver-fresh"}]}],
                        },
                    ]
                }

            def fake_http_post(url, headers=None, json_body=None, **kwargs):
                calls.append(json_body)
                return FakeResponse(200, {"success": True})

            self.mod.fetch_dingtalk_yida_process_instance = fake_fetch_process_instance
            self.mod.fetch_dingtalk_yida_operation_records = fake_operation_records
            self.mod.http_post = fake_http_post
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-REFRESH",
                "processInstanceId": "PROC-REFRESH",
                "taskId": "TASK-STALE",
                "currentActivityId": "node_ai_old",
                "flowTaskUserId": "approver-stale",
            }
            warning = self.mod.complete_flow_task(payload, "return_to_drafter", "return")
            self.assertEqual(warning, "")
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0]["taskId"], "TASK-FRESH")
            self.assertEqual(calls[0]["currentActivityId"], "node_ai_fresh")
            self.assertEqual(calls[0]["userId"], "approver-fresh")
            self.assertTrue(any(item.get("stage") == "currentTodoContextSelected" for item in payload.get("_restartAttempts") or []))
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)
            restore_env("YIDA_RESTART_VERIFY_ENABLED", old_verify)

    def test_restart_instance_falls_back_to_topapi_after_v1_not_found(self):
        self.skipTest("legacy fallback removed; restartInstance now uses DingTalk v2.0 only")
        calls = []
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_restart_url = os.environ.get("DINGTALK_YIDA_RESTART_INSTANCE_URL")
        old_restart_strict = os.environ.get("DINGTALK_YIDA_RESTART_STRICT_URL")
        os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
        os.environ.pop("DINGTALK_YIDA_RESTART_INSTANCE_URL", None)
        os.environ.pop("DINGTALK_YIDA_RESTART_STRICT_URL", None)
        try:
            self.mod.get_dingtalk_access_token = lambda: "token"

            def fake_http_request(method, url, headers=None, json_body=None, **kwargs):
                calls.append((method, url))
                if "/topapi/yida/task/restartinstance" in url:
                    return FakeResponse(200, {"success": True})
                return FakeResponse(404, {"message": "not found"})

            self.mod.http_request = fake_http_request
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "processInstanceId": "PROC-RETURN-FALLBACK",
                "taskId": "88598546039",
                "currentActivityId": "node_ai_review",
                "triggerUserId": "user001",
                "flowTaskUserId": "approver403",
            }
            warning = self.mod.complete_flow_task(payload, "return_to_drafter", "return")
            self.assertEqual(warning, "")
            self.assertTrue(any("/dingtalk/web/" in url and "/yida/task/restartInstance.json" in url for _, url in calls))
            self.assertTrue(any("/topapi/yida/task/restartinstance?access_token=token" in url for _, url in calls))
        finally:
            if old_system_token is None:
                os.environ.pop("YIDA_SYSTEM_TOKEN", None)
            else:
                os.environ["YIDA_SYSTEM_TOKEN"] = old_system_token
            if old_restart_url is None:
                os.environ.pop("DINGTALK_YIDA_RESTART_INSTANCE_URL", None)
            else:
                os.environ["DINGTALK_YIDA_RESTART_INSTANCE_URL"] = old_restart_url
            if old_restart_strict is None:
                os.environ.pop("DINGTALK_YIDA_RESTART_STRICT_URL", None)
            else:
                os.environ["DINGTALK_YIDA_RESTART_STRICT_URL"] = old_restart_strict

    def test_restart_instance_continues_after_non_json_candidate(self):
        self.skipTest("legacy fallback removed; restartInstance now uses DingTalk v2.0 only")
        calls = []
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_restart_url = os.environ.get("DINGTALK_YIDA_RESTART_INSTANCE_URL")
        old_restart_strict = os.environ.get("DINGTALK_YIDA_RESTART_STRICT_URL")
        os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
        os.environ.pop("DINGTALK_YIDA_RESTART_INSTANCE_URL", None)
        os.environ.pop("DINGTALK_YIDA_RESTART_STRICT_URL", None)

        class NonJsonResponse:
            status_code = 200
            headers = {"content-type": "text/html"}

            def json(self):
                raise json.JSONDecodeError("bad", "<html></html>", 0)

        try:
            self.mod.get_dingtalk_access_token = lambda: "token"

            def fake_http_request(method, url, headers=None, json_body=None, form_data=None, **kwargs):
                calls.append((method, url, headers, json_body, form_data))
                if "/dingtalk/web/" in url and "/yida/task/restartInstance.json" in url:
                    return FakeResponse(200, {"success": True})
                if "/topapi/yida/task/restartinstance" in url:
                    return NonJsonResponse()
                return FakeResponse(404, {"message": "not found"})

            self.mod.http_request = fake_http_request
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "processInstanceId": "PROC-RETURN-NONJSON",
                "taskId": "88598546039",
                "currentActivityId": "node_ai_review",
                "triggerUserId": "user001",
            }
            warning = self.mod.complete_flow_task(payload, "return_to_drafter", "return")
            self.assertEqual(warning, "")
            yida_call = next(call for call in calls if "/dingtalk/web/" in call[1] and "/yida/task/restartInstance.json" in call[1])
            self.assertEqual(yida_call[0], "POST")
            self.assertIsNone(yida_call[3])
            self.assertEqual(yida_call[4]["processInstanceId"], "PROC-RETURN-NONJSON")
            self.assertEqual(yida_call[4]["systemToken"], "system-token")
        finally:
            if old_system_token is None:
                os.environ.pop("YIDA_SYSTEM_TOKEN", None)
            else:
                os.environ["YIDA_SYSTEM_TOKEN"] = old_system_token
            if old_restart_url is None:
                os.environ.pop("DINGTALK_YIDA_RESTART_INSTANCE_URL", None)
            else:
                os.environ["DINGTALK_YIDA_RESTART_INSTANCE_URL"] = old_restart_url
            if old_restart_strict is None:
                os.environ.pop("DINGTALK_YIDA_RESTART_STRICT_URL", None)
            else:
                os.environ["DINGTALK_YIDA_RESTART_STRICT_URL"] = old_restart_strict

    def test_restart_instance_continues_after_candidate_business_error(self):
        self.skipTest("legacy fallback removed; restartInstance now uses DingTalk v2.0 only")
        calls = []
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_restart_url = os.environ.get("DINGTALK_YIDA_RESTART_INSTANCE_URL")
        old_restart_strict = os.environ.get("DINGTALK_YIDA_RESTART_STRICT_URL")
        os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
        os.environ.pop("DINGTALK_YIDA_RESTART_INSTANCE_URL", None)
        os.environ.pop("DINGTALK_YIDA_RESTART_STRICT_URL", None)
        try:
            self.mod.get_dingtalk_access_token = lambda: "token"

            def fake_http_request(method, url, headers=None, json_body=None, form_data=None, **kwargs):
                calls.append((method, url))
                if "/dingtalk/web/" in url and "/yida/task/restartInstance.json" in url:
                    return FakeResponse(200, {"success": True})
                if url.endswith("/yida/task/restartInstance.json"):
                    return FakeResponse(200, {
                        "success": False,
                        "errorCode": "TIANSHU_101001",
                        "errorMsg": "参数校验失败：appType",
                    })
                return FakeResponse(404, {"message": "not found"})

            self.mod.http_request = fake_http_request
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "processInstanceId": "PROC-RETURN-BUSINESS-ERROR",
                "taskId": "88598546039",
                "currentActivityId": "node_ai_review",
                "triggerUserId": "user001",
            }
            warning = self.mod.complete_flow_task(payload, "return_to_drafter", "return")
            self.assertEqual(warning, "")
            self.assertTrue(any(url.endswith("/yida/task/restartInstance.json") for _, url in calls))
            self.assertTrue(any("/dingtalk/web/" in url and "/yida/task/restartInstance.json" in url for _, url in calls))
        finally:
            if old_system_token is None:
                os.environ.pop("YIDA_SYSTEM_TOKEN", None)
            else:
                os.environ["YIDA_SYSTEM_TOKEN"] = old_system_token
            if old_restart_url is None:
                os.environ.pop("DINGTALK_YIDA_RESTART_INSTANCE_URL", None)
            else:
                os.environ["DINGTALK_YIDA_RESTART_INSTANCE_URL"] = old_restart_url
            if old_restart_strict is None:
                os.environ.pop("DINGTALK_YIDA_RESTART_STRICT_URL", None)
            else:
                os.environ["DINGTALK_YIDA_RESTART_STRICT_URL"] = old_restart_strict

    def test_restart_instance_does_not_call_legacy_fallbacks(self):
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        old_verify = os.environ.get("YIDA_RESTART_VERIFY_ENABLED")
        os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
        os.environ["YIDA_USER_ID"] = "query-user"
        os.environ["YIDA_RESTART_VERIFY_ENABLED"] = "false"
        captured = {}
        try:
            self.mod.get_dingtalk_access_token = lambda: "token"
            self.install_restart_context_mocks(
                process_id="PROC-RETURN-NO-LEGACY",
                task_id="88598546039",
                current_activity_id="node_ai_review",
                user_id="approver-no-legacy",
            )
            self.mod.http_request = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("legacy fallback must not be used"))

            def fake_http_post(url, headers=None, json_body=None, **kwargs):
                captured["url"] = url
                captured["json_body"] = json_body
                return FakeResponse(200, {"success": True})

            self.mod.http_post = fake_http_post
            warning = self.mod.complete_flow_task({
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-RETURN-001",
                "processInstanceId": "PROC-RETURN-NO-LEGACY",
                "triggerUserId": "user001",
            }, "return_to_drafter", "return")
            self.assertEqual(warning, "")
            self.assertIn("/v2.0/yida/processes/instances/restartInstance", captured["url"])
            self.assertNotIn("/topapi/", captured["url"])
            self.assertNotIn("/yida/task/restartInstance.json", captured["url"])
        finally:
            if old_system_token is None:
                os.environ.pop("YIDA_SYSTEM_TOKEN", None)
            else:
                os.environ["YIDA_SYSTEM_TOKEN"] = old_system_token
            restore_env("YIDA_USER_ID", old_user_id)
            if old_verify is None:
                os.environ.pop("YIDA_RESTART_VERIFY_ENABLED", None)
            else:
                os.environ["YIDA_RESTART_VERIFY_ENABLED"] = old_verify

    def test_operation_records_uses_new_openapi_query(self):
        captured = {}

        def fake_http_get(url, headers=None, params=None, **kwargs):
            captured["url"] = url
            captured["headers"] = headers
            captured["params"] = params
            return FakeResponse(200, {"result": [{"type": "HISTORY", "taskId": "TASK-OLD"}]})

        self.mod.http_get = fake_http_get
        result = self.mod.fetch_dingtalk_yida_operation_records(
            {"appType": self.mod.APP_TYPE_DEFAULT},
            "PROC-OP-001",
            "user001",
            "system-token",
            "access-token",
        )
        self.assertEqual(result["result"][0]["taskId"], "TASK-OLD")
        self.assertIn("/v1.0/yida/processes/operationRecords", captured["url"])
        self.assertEqual(captured["headers"]["x-acs-dingtalk-access-token"], "access-token")
        self.assertEqual(captured["params"]["appType"], self.mod.APP_TYPE_DEFAULT)
        self.assertEqual(captured["params"]["systemToken"], "system-token")
        self.assertEqual(captured["params"]["userId"], "user001")
        self.assertEqual(captured["params"]["language"], "zh_CN")
        self.assertEqual(captured["params"]["processInstanceId"], "PROC-OP-001")
        self.assertEqual(captured["params"]["env"], "vpc")
        self.assertIn("env", sorted(captured["params"].keys()))

    def test_operation_records_passes_vpc_env_when_configured(self):
        captured = {}

        def fake_http_get(url, headers=None, params=None, **kwargs):
            captured["params"] = params
            return FakeResponse(200, {"result": []})

        self.mod.http_get = fake_http_get
        self.mod.fetch_dingtalk_yida_operation_records(
            {"appType": self.mod.APP_TYPE_DEFAULT, "env": "vpc"},
            "PROC-OP-VPC",
            "user001",
            "system-token",
            "access-token",
        )
        self.assertEqual(captured["params"]["env"], "vpc")

    def test_dingtalk_records_smoke_returns_record_summaries_and_context(self):
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            self.mod.get_dingtalk_access_token = lambda: "access-token"

            def fake_http_get(url, headers=None, params=None, **kwargs):
                return FakeResponse(200, {
                    "result": [
                        {
                            "type": "TODO",
                            "actionExt": "doing",
                            "processInstanceId": "PROC-SMOKE",
                            "taskId": "TASK-SMOKE",
                            "activityId": "node_ai_review",
                            "executorId": "approver-smoke",
                        }
                    ]
                })

            self.mod.http_get = fake_http_get
            result = self.mod.run_dingtalk_records_smoke(
                FakeContext({}),
                {
                    "appType": self.mod.APP_TYPE_DEFAULT,
                    "processInstanceId": "PROC-SMOKE",
                    "userId": "query-user",
                },
                "records-smoke-001",
            )
            self.assertTrue(result["success"])
            self.assertEqual(result["recordCount"], 1)
            self.assertTrue(result["recordSummaries"][0]["isCurrentTask"])
            self.assertEqual(result["resolvedRestartContext"]["currentActivityId"], "node_ai_review")
            self.assertEqual(result["resolvedRestartContext"]["targetActivityId"], "sid-restartevent")
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)

    def test_return_target_activity_uses_official_operation_records(self):
        calls = []
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "user001"
            self.mod.get_dingtalk_access_token = lambda: "access-token"

            def fake_yida_get(*args, **kwargs):
                raise AssertionError("legacy yida_get must not be used for operationRecords")

            def fake_http_get(url, headers=None, params=None, **kwargs):
                calls.append((url, params))
                return FakeResponse(200, {
                    "result": [
                        {
                            "type": "NEW_PROCESS",
                            "actionExt": "submit",
                            "activityId": "sid-restartevent",
                        }
                    ]
                })

            self.mod.yida_get = fake_yida_get
            self.mod.http_get = fake_http_get
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "processInstanceId": "PROC-TARGET-001",
                "flowTaskUserId": "approver001",
            }
            target = self.mod.resolve_return_target_activity_id(
                payload,
                "node_ai_review",
                "approver001",
                "system-token",
                "access-token",
            )
            self.assertEqual(target, "sid-restartevent")
            self.assertEqual(len(calls), 1)
            self.assertIn("/v1.0/yida/processes/operationRecords", calls[0][0])
            self.assertEqual(calls[0][1]["env"], "vpc")
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)

    def test_operation_records_ignores_start_event_when_extracting_current_task(self):
        data = {
            "result": [
                {
                    "type": "NEW_PROCESS",
                    "actionExt": "submit",
                    "taskId": "111",
                    "activityId": "sid-restartevent",
                    "userId": "drafter001",
                    "showName": "submit",
                },
                {
                    "type": "TODO",
                    "actionExt": "doing",
                    "taskId": "222",
                    "activityId": "node_ai_review",
                    "executorId": "approver001",
                    "showName": "AI review",
                },
            ]
        }
        result = self.mod.extract_current_task_context_from_operation_records(data)
        self.assertEqual(result["taskId"], "222")
        self.assertEqual(result["activityId"], "node_ai_review")
        self.assertEqual(result["userId"], "approver001")

    def test_restart_context_accepts_action_ext_doing_current_task(self):
        payload = {"processInstanceId": "PROC-ACTION-EXT"}
        records = [
            {
                "type": "NEW_PROCESS",
                "actionExt": "submit",
                "processInstanceId": "PROC-ACTION-EXT",
                "activityId": "sid-restartevent",
                "operatorUserId": "drafter001",
            },
            {
                "type": "TODO",
                "actionExt": "doing",
                "processInstanceId": "PROC-ACTION-EXT",
                "taskId": "TASK-ACTION-EXT",
                "activityId": "node_ai_review",
                "domainList": [{"operatorAgentIdList": [{"userId": "approver-action-ext"}]}],
                "operatorUserId": "operator-action-ext",
            },
        ]
        result = self.mod.resolve_restart_context_from_operation_records(payload, records)
        self.assertEqual(result["taskId"], "TASK-ACTION-EXT")
        self.assertEqual(result["currentActivityId"], "node_ai_review")
        self.assertEqual(result["targetActivityId"], "sid-restartevent")
        self.assertEqual(result["userId"], "operator-action-ext")

    def test_restart_context_accepts_running_status_current_task(self):
        payload = {"processInstanceId": "PROC-RUNNING"}
        records = [
            {
                "type": "TODO",
                "taskStatus": "RUNNING",
                "processInstanceId": "PROC-RUNNING",
                "taskId": "TASK-RUNNING",
                "activityId": "node_ai_review",
                "executorId": "approver-running",
            },
        ]
        result = self.mod.resolve_restart_context_from_operation_records(payload, records)
        self.assertEqual(result["taskId"], "TASK-RUNNING")
        self.assertEqual(result["currentActivityId"], "node_ai_review")
        self.assertEqual(result["targetActivityId"], "sid-restartevent")
        self.assertEqual(result["userId"], "approver-running")

    def test_restart_context_selects_unique_task_matching_expected_user(self):
        payload = {
            "processInstanceId": "PROC-MULTI",
            "flowTaskUserId": "approver-selected",
        }
        records = [
            {
                "type": "TODO",
                "actionExt": "doing",
                "processInstanceId": "PROC-MULTI",
                "taskId": "TASK-OTHER",
                "activityId": "node_other",
                "executorId": "approver-other",
            },
            {
                "type": "TODO",
                "actionExt": "doing",
                "processInstanceId": "PROC-MULTI",
                "taskId": "TASK-SELECTED",
                "activityId": "node_ai_review",
                "executorId": "approver-selected",
            },
        ]
        result = self.mod.resolve_restart_context_from_operation_records(payload, records)
        self.assertEqual(result["taskId"], "TASK-SELECTED")
        self.assertEqual(result["currentActivityId"], "node_ai_review")
        self.assertEqual(result["userId"], "approver-selected")

    def test_restart_context_uses_write_user_when_operation_record_omits_user(self):
        payload = {
            "processInstanceId": "PROC-AI-NO-USER",
            "writeUserId": "883276204",
        }
        records = [
            {
                "type": "NEW_PROCESS",
                "action": "SUBMIT",
                "processInstanceId": "PROC-AI-NO-USER",
                "activityId": "sid-restartevent",
            },
            {
                "type": "TODO",
                "actionExt": "doing",
                "processInstanceId": "PROC-AI-NO-USER",
                "taskId": "91490636645",
                "activityId": "node_ai_review",
                "showName": "AI review",
            },
        ]
        result = self.mod.resolve_restart_context_from_operation_records(payload, records)
        self.assertEqual(result["taskId"], "91490636645")
        self.assertEqual(result["currentActivityId"], "node_ai_review")
        self.assertEqual(result["targetActivityId"], "sid-restartevent")
        self.assertEqual(result["userId"], "883276204")

    def test_restart_context_prefers_ai_review_task_when_multiple_todo_records(self):
        payload = {"processInstanceId": "PROC-MULTI-AI"}
        records = [
            {
                "type": "TODO",
                "actionExt": "doing",
                "processInstanceId": "PROC-MULTI-AI",
                "taskId": "TASK-OTHER",
                "activityId": "node_other",
                "operatorUserId": "approver-other",
                "showName": "Other approval",
            },
            {
                "type": "TODO",
                "actionExt": "doing",
                "processInstanceId": "PROC-MULTI-AI",
                "taskId": "TASK-AI",
                "activityId": "node_ai_review",
                "operatorUserId": "approver-ai",
                "showName": "AI自动审查",
            },
        ]
        result = self.mod.resolve_restart_context_from_operation_records(payload, records)
        self.assertEqual(result["taskId"], "TASK-AI")
        self.assertEqual(result["currentActivityId"], "node_ai_review")
        self.assertEqual(result["userId"], "approver-ai")

    def test_operation_records_uses_todo_operator_user_as_current_approver(self):
        data = {
            "result": [
                {
                    "type": "TODO",
                    "actionExt": "doing",
                    "taskId": "222",
                    "activityId": "node_ai_review",
                    "userId": "operator-not-approver",
                    "operatorUserId": "operator-not-approver",
                    "showName": "AI review",
                }
            ]
        }
        result = self.mod.extract_current_task_context_from_operation_records(data)
        self.assertEqual(result["taskId"], "222")
        self.assertEqual(result["activityId"], "node_ai_review")
        self.assertEqual(result["userId"], "operator-not-approver")

    def test_operation_records_success_attempt_includes_current_todo_summary(self):
        def fake_http_get(url, headers=None, params=None, **kwargs):
            return FakeResponse(200, {
                "result": [
                    {
                        "type": "TODO",
                        "actionExt": "doing",
                        "processInstanceId": "PROC-OP-SUMMARY",
                        "taskId": "TASK-OP-SUMMARY",
                        "activityId": "node_ai_review",
                        "operatorName": "当前审批人",
                        "operatorUserId": "approver-summary-001",
                    },
                    {
                        "type": "HISTORY",
                        "processInstanceId": "PROC-OP-SUMMARY",
                        "taskId": "TASK-HISTORY",
                        "activityId": "sid-restartevent",
                        "operatorUserId": "drafter001",
                    },
                ]
            })

        self.mod.http_get = fake_http_get
        payload = {"appType": self.mod.APP_TYPE_DEFAULT}
        self.mod.fetch_dingtalk_yida_operation_records(
            payload,
            "PROC-OP-SUMMARY",
            "query-user",
            "system-token",
            "access-token",
        )
        success_attempt = payload["_restartAttempts"][-1]
        self.assertEqual(success_attempt["stage"], "operationRecords")
        self.assertEqual(success_attempt["result"], "success")
        self.assertEqual(success_attempt["recordCount"], 2)
        self.assertEqual(success_attempt["currentTodoCount"], 1)
        self.assertEqual(success_attempt["currentTodoSummaries"][0]["operatorName"], "当前审批人")
        self.assertEqual(success_attempt["currentTodoSummaries"][0]["operatorUserId"], self.mod.mask_identifier("approver-summary-001"))

    def test_operation_records_ignores_history_operator_user_as_current_approver(self):
        payload = {"processInstanceId": "PROC-HISTORY-OPERATOR"}
        records = [
            {
                "type": "HISTORY",
                "action": "AGREE",
                "processInstanceId": "PROC-HISTORY-OPERATOR",
                "taskId": "TASK-HISTORY",
                "activityId": "node_ai_review",
                "operatorUserId": "history-operator",
            }
        ]
        result = self.mod.resolve_restart_context_from_operation_records(payload, records)
        self.assertEqual(result, {})
        self.assertTrue(any(
            item.get("reason") == "no current task in operationRecords"
            for item in payload.get("_restartAttempts") or []
        ))

    def test_operation_records_start_event_only_returns_empty_task_context(self):
        data = {
            "result": [
                {
                    "type": "NEW_PROCESS",
                    "actionExt": "submit",
                    "taskId": "111",
                    "activityId": "sid-restartevent",
                    "userId": "drafter001",
                    "showName": "submit",
                }
            ]
        }
        result = self.mod.extract_current_task_context_from_operation_records(data)
        self.assertEqual(result, {"taskId": "", "activityId": "", "userId": ""})

    def test_restart_context_rejects_mismatched_process_instance(self):
        payload = {"processInstanceId": "PROC-CURRENT"}
        records = [
            {
                "type": "TODO",
                "taskType": "TODO",
                "processInstanceId": "PROC-OTHER",
                "taskId": "TASK-OTHER",
                "activityId": "node_ai_review",
                "domainList": [{"operatorAgentIdList": [{"userId": "approver001"}]}],
            }
        ]
        result = self.mod.resolve_restart_context_from_operation_records(payload, records)
        self.assertEqual(result, {})
        self.assertTrue(any(
            item.get("reason") == "processInstanceId mismatch"
            for item in payload.get("_restartAttempts") or []
        ))

    def test_restart_context_rejects_history_only_records(self):
        payload = {"processInstanceId": "PROC-HISTORY"}
        records = [
            {
                "type": "HISTORY",
                "action": "AGREE",
                "processInstanceId": "PROC-HISTORY",
                "taskId": "TASK-HISTORY",
                "activityId": "node_ai_review",
                "domainList": [{"operatorAgentIdList": [{"userId": "approver001"}]}],
                "operateTimeGMT": "2026-06-03 12:00:00",
            }
        ]
        result = self.mod.resolve_restart_context_from_operation_records(payload, records)
        self.assertEqual(result, {})
        self.assertTrue(any(
            item.get("reason") == "no current task in operationRecords"
            for item in payload.get("_restartAttempts") or []
        ))

    def test_operation_records_does_not_overwrite_existing_task_context(self):
        self.mod.fetch_dingtalk_yida_operation_records = lambda *args, **kwargs: {
            "result": [
                {
                    "type": "TODO",
                    "actionExt": "doing",
                    "taskId": "OP-TASK-OLD",
                    "activityId": "node_old",
                    "executorId": "op-user-old",
                    "showName": "AI review",
                }
            ]
        }
        payload = {
            "taskId": "INFO-TASK-CURRENT",
            "currentActivityId": "node_current",
            "flowTaskUserId": "info-user-current",
        }
        self.mod.hydrate_task_context_from_operation_records(
            payload,
            "PROC-001",
            "user001",
            "system-token",
            "access-token",
        )
        self.assertEqual(payload["taskId"], "INFO-TASK-CURRENT")
        self.assertEqual(payload["currentActivityId"], "node_current")
        self.assertEqual(payload["flowTaskUserId"], "info-user-current")

    def test_resolve_official_process_context_replaces_wrong_process_id(self):
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        calls = []
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "user001"
            self.mod.get_dingtalk_access_token = lambda: "access-token"

            fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]

            def fake_http_request(method, url, headers=None, json_body=None, **kwargs):
                calls.append((method, url, json_body))
                if "/v2.0/yida/forms/instances/ids/" in url:
                    return FakeResponse(200, {"data": ["FINST-STRICT-001"]})
                if "/v1.0/yida/processes/instanceIds" in url:
                    return FakeResponse(200, {"data": ["PROC-STRICT-001"]})
                raise AssertionError("unexpected request {}".format(url))

            def fake_http_get(url, headers=None, params=None, **kwargs):
                calls.append(("GET", url, params))
                if "/v1.0/yida/processes/instancesInfos/WRONG-PROC-001" in url:
                    return FakeResponse(500, {
                        "code": "innerError",
                        "message": "not found",
                    }, text='{"code":"innerError","message":"not found"}')
                if "/v1.0/yida/processes/instancesInfos/PROC-STRICT-001" in url:
                    return FakeResponse(200, {
                        "processInstanceId": "PROC-STRICT-001",
                        "formUuid": self.mod.REQUEST_FORM_UUID,
                        "formInstId": "FINST-STRICT-001",
                        "formData": {
                            fields["documentNo"]: "DOC-STRICT-001",
                        },
                    })
                if "/v1.0/yida/processes/operationRecords" in url:
                    return FakeResponse(200, {
                        "result": [
                            {
                                "type": "TODO",
                                "actionExt": "doing",
                                "taskId": "88598546039",
                                "activityId": "node_ai_review",
                                "executorId": "approver-strict-001",
                                "showName": "AI review",
                            }
                        ]
                    })
                raise AssertionError("unexpected get {}".format(url))

            self.mod.http_request = fake_http_request
            self.mod.http_get = fake_http_get
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-STRICT-001",
                "documentNo": "DOC-STRICT-001",
                "processInstanceId": "WRONG-PROC-001",
                "triggerUserId": "user001",
            }
            self.mod.ensure_flow_runtime_context(payload, True)
            self.assertEqual(payload["processInstanceId"], "PROC-STRICT-001")
            self.assertEqual(payload["taskId"], "88598546039")
            self.assertEqual(payload["currentActivityId"], "node_ai_review")
            self.assertEqual(payload["flowTaskUserId"], "approver-strict-001")
            self.assertTrue(any("/v1.0/yida/processes/instanceIds" in call[1] for call in calls))
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)

    def test_source_form_instance_lookup_does_not_fall_back_to_document_no_by_default(self):
        fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]
        payload = {
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-STRICT-SOURCE-001",
            "documentNo": "DOC-SHOULD-NOT-BE-USED",
        }
        result = self.mod.build_source_search_json_candidates(payload)
        names = [name for name, _ in result]
        self.assertIn("formInstId", names)
        self.assertIn("formInstanceId", names)
        self.assertIn("masterFormInstId", names)
        self.assertNotIn("documentNo", names)
        self.assertTrue(all(fields["documentNo"] not in body for _, body in result))

    def test_form_instance_ids_response_without_process_id_is_not_misused(self):
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            os.environ["YIDA_USER_ID"] = "user001"
            self.mod.get_dingtalk_access_token = lambda: "access-token"

            def fake_http_request(method, url, headers=None, json_body=None, **kwargs):
                if "/v2.0/yida/forms/instances/ids/" in url:
                    return FakeResponse(200, {"data": ["FINST-ONLY-001"]})
                if "/v1.0/yida/processes/instanceIds" in url:
                    return FakeResponse(200, {"data": []})
                raise AssertionError("unexpected request {}".format(url))

            self.mod.http_request = fake_http_request
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-ONLY-001",
                "triggerUserId": "user001",
            }
            self.mod.ensure_flow_runtime_context(payload, True)
            self.assertNotEqual(payload.get("processInstanceId"), "FINST-ONLY-001")
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)
            restore_env("YIDA_USER_ID", old_user_id)

    def test_restart_instance_http_error_includes_redacted_response_preview(self):
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
        os.environ["YIDA_USER_ID"] = "query-user"
        try:
            self.mod.get_dingtalk_access_token = lambda: "access-token-secret"
            self.install_restart_context_mocks(
                process_id="PROC-RETURN-403",
                task_id="88598546039",
                current_activity_id="node_ai_review",
                user_id="approver403",
            )

            def fake_http_post(url, headers=None, json_body=None, **kwargs):
                return FakeResponse(
                    403,
                    {},
                    text='{"code":"Forbidden.AccessDenied","message":"access_token=access-token-secret denied"}',
                )

            self.mod.http_post = fake_http_post
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-RETURN-001",
                "processInstanceId": "PROC-RETURN-403",
                "triggerUserId": "user001",
            }
            warning = self.mod.complete_flow_task(payload, "return_to_drafter", "return")
            self.assertIn("HTTP 403", warning)
            self.assertIn("Forbidden.AccessDenied", warning)
            self.assertNotIn("access-token-secret", warning)
            self.assertEqual(payload["_restartAttempts"][-1]["statusCode"], 403)
            self.assertIn("Forbidden.AccessDenied", payload["_restartAttempts"][-1]["responsePreview"])
            self.assertNotIn("access-token-secret", payload["_restartAttempts"][-1]["responsePreview"])
        finally:
            if old_system_token is None:
                os.environ.pop("YIDA_SYSTEM_TOKEN", None)
            else:
                os.environ["YIDA_SYSTEM_TOKEN"] = old_system_token
            restore_env("YIDA_USER_ID", old_user_id)

    def test_verify_restart_instance_effect_detects_unchanged_todo(self):
        self.mod.http_get = lambda *args, **kwargs: FakeResponse(200, {
            "result": [
                {
                    "type": "TODO",
                    "actionExt": "doing",
                    "taskId": "TASK-UNCHANGED",
                    "activityId": "node_ai_review",
                }
            ],
        })
        result = self.mod.verify_restart_instance_effect(
            {"appType": self.mod.APP_TYPE_DEFAULT},
            "TASK-UNCHANGED",
            "PROC-UNCHANGED",
            "node_ai_review",
            "user001",
            "system-token",
            "access-token",
        )
        self.assertEqual(result, "unchanged")

    def test_verify_restart_instance_effect_accepts_changed_task(self):
        self.mod.http_get = lambda *args, **kwargs: FakeResponse(200, {
            "result": [
                {
                    "type": "TODO",
                    "actionExt": "doing",
                    "taskId": "TASK-NEW",
                    "activityId": "sid-restartevent",
                }
            ],
        })
        result = self.mod.verify_restart_instance_effect(
            {"appType": self.mod.APP_TYPE_DEFAULT},
            "TASK-OLD",
            "PROC-CHANGED",
            "node_ai_review",
            "user001",
            "system-token",
            "access-token",
        )
        self.assertEqual(result, "changed")

    def test_return_flow_task_requires_task_and_process_ids(self):
        old_branch_enabled = os.environ.get("YIDA_FLOW_BRANCH_RETURN_ENABLED")
        os.environ["YIDA_FLOW_BRANCH_RETURN_ENABLED"] = "false"
        try:
            warning = self.mod.complete_flow_task({
                "processInstanceId": "PROC-RETURN-002",
            }, "return_to_drafter", "退回修改")
            self.assertIn("taskId/processInstanceId missing", warning)
        finally:
            if old_branch_enabled is None:
                os.environ.pop("YIDA_FLOW_BRANCH_RETURN_ENABLED", None)
            else:
                os.environ["YIDA_FLOW_BRANCH_RETURN_ENABLED"] = old_branch_enabled

    def test_return_flow_task_requires_user_and_system_token(self):
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            warning = self.mod.complete_flow_task({
                "processInstanceId": "PROC-RETURN-REQ",
            }, "return_to_drafter", "return")
            self.assertIn("taskId/processInstanceId missing", warning)

            os.environ.pop("YIDA_SYSTEM_TOKEN", None)
            warning = self.mod.complete_flow_task({
                "processInstanceId": "PROC-RETURN-REQ",
                "triggerUserId": "user001",
            }, "return_to_drafter", "return")
            self.assertIn("taskId/processInstanceId missing", warning)
        finally:
            if old_system_token is None:
                os.environ.pop("YIDA_SYSTEM_TOKEN", None)
            else:
                os.environ["YIDA_SYSTEM_TOKEN"] = old_system_token

    def test_return_flow_task_does_not_use_trigger_user_as_approver(self):
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        try:
            os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
            self.mod.get_dingtalk_access_token = lambda: "token"
            self.mod.http_post = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("restart should not be called"))
            warning = self.mod.complete_flow_task({
                "processInstanceId": "PROC-TRIGGER-ONLY",
                "triggerUserId": "drafter001",
            }, "return_to_drafter", "return")
            self.assertIn("taskId/processInstanceId missing", warning)
        finally:
            restore_env("YIDA_SYSTEM_TOKEN", old_system_token)

    def test_return_flow_task_passes_explicit_target_activity_id(self):
        captured = {}
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        old_verify = os.environ.get("YIDA_RESTART_VERIFY_ENABLED")
        os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
        os.environ["YIDA_USER_ID"] = "query-user"
        os.environ["YIDA_RESTART_VERIFY_ENABLED"] = "false"
        try:
            self.mod.get_dingtalk_access_token = lambda: "token"

            def fake_fetch_process_instance(payload, process_instance_id):
                return {
                    "processInstanceId": "PROC-RETURN-003",
                    "formUuid": self.mod.REQUEST_FORM_UUID,
                    "formInstId": "FINST-RETURN-003",
                }

            def fake_operation_records(payload, process_instance_id, user_id, system_token, access_token):
                return {
                    "result": [
                        {
                            "type": "TODO",
                            "taskType": "TODO",
                            "processInstanceId": "PROC-RETURN-003",
                            "taskId": "88598546039",
                            "activityId": "node_ai_review",
                            "domainList": [{"operatorAgentIdList": [{"userId": "approver-target"}]}],
                        }
                    ]
                }

            def fake_http_post(url, headers=None, json_body=None, **kwargs):
                captured["url"] = url
                captured["headers"] = headers
                captured["json_body"] = json_body
                return FakeResponse(200, {"success": True})

            self.mod.fetch_dingtalk_yida_process_instance = fake_fetch_process_instance
            self.mod.fetch_dingtalk_yida_operation_records = fake_operation_records
            self.mod.http_post = fake_http_post
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-RETURN-003",
                "processInstanceId": "PROC-RETURN-003",
                "targetActivityId": "sid-restartevent",
                "triggerUserId": "5409136832758660",
            }
            warning = self.mod.complete_flow_task(payload, "return_to_drafter", "退回修改")
            self.assertEqual(warning, "")
            self.assertIn("/v2.0/yida/processes/instances/restartInstance", captured["url"])
            self.assertEqual(captured["json_body"]["taskId"], "88598546039")
            self.assertEqual(captured["json_body"]["targetActivityId"], "sid-restartevent")
            self.assertEqual(captured["json_body"]["userId"], "approver-target")
        finally:
            if old_system_token is None:
                os.environ.pop("YIDA_SYSTEM_TOKEN", None)
            else:
                os.environ["YIDA_SYSTEM_TOKEN"] = old_system_token
            restore_env("YIDA_USER_ID", old_user_id)
            if old_verify is None:
                os.environ.pop("YIDA_RESTART_VERIFY_ENABLED", None)
            else:
                os.environ["YIDA_RESTART_VERIFY_ENABLED"] = old_verify

    def test_return_flow_task_failure_does_not_fallback_to_disagree(self):
        old_system_token = os.environ.get("YIDA_SYSTEM_TOKEN")
        old_user_id = os.environ.get("YIDA_USER_ID")
        os.environ["YIDA_SYSTEM_TOKEN"] = "system-token"
        os.environ["YIDA_USER_ID"] = "query-user"
        try:
            self.mod.get_dingtalk_access_token = lambda: "token"
            self.mod.execute_disagree_flow_task = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("DISAGREE must not be used"))
            self.install_restart_context_mocks(
                process_id="PROC-RETURN-004",
                task_id="88598546039",
                current_activity_id="node_ai_review",
                user_id="approver-fail",
            )

            def fake_http_post(url, headers=None, json_body=None, **kwargs):
                return FakeResponse(200, {"success": False, "errorCode": "PERMISSION_DENIED", "message": "not allowed"})

            self.mod.http_post = fake_http_post
            payload = {
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-RETURN-001",
                "processInstanceId": "PROC-RETURN-004",
                "triggerUserId": "user001",
                "returnStrategy": "execute_disagree",
            }
            warning = self.mod.complete_flow_task(payload, "return_to_drafter", "退回修改")
            self.assertIn("restartInstance failed", warning)
            self.assertIn("PERMISSION_DENIED", warning)
        finally:
            if old_system_token is None:
                os.environ.pop("YIDA_SYSTEM_TOKEN", None)
            else:
                os.environ["YIDA_SYSTEM_TOKEN"] = old_system_token
            restore_env("YIDA_USER_ID", old_user_id)

    def test_notify_failure_does_not_block_success_persistence(self):
        old_notify = os.environ.get("DINGTALK_NOTIFY_ENABLED")
        os.environ["DINGTALK_NOTIFY_ENABLED"] = "true"
        try:
            self.mod.create_review_record = lambda *args, **kwargs: "FINST-RECORD-001"
            self.mod.update_formal_success = lambda *args, **kwargs: None
            self.mod.complete_flow_task = lambda *args, **kwargs: ""
            self.mod.send_dingtalk_work_notification = lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("notify down"))
            payload = {
                "mode": "formal",
                "requestId": "formal-notify-fail-001",
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-001",
                "documentType": "请示",
                "documentTitle": "测试",
                "triggerUserId": "trigger001",
                "notifyReviewerUserIds": ["reviewer001"],
            }
            parsed = {
                "reviewConclusion": "通过",
                "riskSummary": "无",
                "redCount": 0,
                "yellowCount": 0,
                "blueCount": 0,
                "details": [],
            }
            result = self.mod.persist_success(payload, parsed, 1, 0)
            self.assertTrue(result["success"])
            self.assertIn("DingTalk notify failed", result["warnings"][0])
        finally:
            if old_notify is None:
                os.environ.pop("DINGTALK_NOTIFY_ENABLED", None)
            else:
                os.environ["DINGTALK_NOTIFY_ENABLED"] = old_notify

    def test_persist_success_keeps_review_record_history_per_round(self):
        create_calls = []

        def fake_create_review_record(payload, parsed, now_ms, status_text, review_count):
            create_calls.append({
                "requestId": payload.get("requestId"),
                "statusText": status_text,
                "reviewCount": review_count,
            })
            return "FINST-RECORD-{}".format(review_count)

        self.mod.create_review_record = fake_create_review_record
        self.mod.update_formal_success = lambda *args, **kwargs: ""
        self.mod.safe_complete_flow_task = lambda *args, **kwargs: ""
        self.mod.notify_formal_review_result = lambda *args, **kwargs: ""
        self.mod.safe_write_flow_diagnostics = lambda *args, **kwargs: ""
        payload = {
            "mode": "formal",
            "requestId": "formal-history-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-HISTORY-001",
            "documentType": "请示",
            "documentTitle": "测试",
            "triggerUserId": "trigger001",
        }
        parsed = {
            "reviewConclusion": "待确认",
            "riskSummary": "存在一项需人工复核的问题。",
            "redCount": 0,
            "yellowCount": 1,
            "blueCount": 0,
            "details": [],
        }
        first = self.mod.persist_success(dict(payload), parsed, 1, 0)
        second = self.mod.persist_success(dict(payload), parsed, 2, 1)
        self.assertTrue(first["success"])
        self.assertTrue(second["success"])
        self.assertEqual(first["recordId"], "FINST-RECORD-1")
        self.assertEqual(second["recordId"], "FINST-RECORD-2")
        self.assertEqual([item["reviewCount"] for item in create_calls], [1, 2])
        self.assertEqual([item["statusText"] for item in create_calls], ["审查完成", "审查完成"])

    def test_persist_success_passes_yellow_only_without_return_count_increment(self):
        captured = {}
        self.mod.create_review_record = lambda *args, **kwargs: "FINST-RECORD-YELLOW"

        def fake_update_formal_success(payload, parsed, record_id, now_ms, review_count, return_modify_count):
            captured["returnModifyCount"] = return_modify_count
            return ""

        def fake_complete_flow_task(payload, route_decision, remark):
            captured["routeDecision"] = route_decision
            return ""

        self.mod.update_formal_success = fake_update_formal_success
        self.mod.safe_complete_flow_task = fake_complete_flow_task
        self.mod.notify_formal_review_result = lambda *args, **kwargs: ""
        self.mod.safe_write_flow_diagnostics = lambda *args, **kwargs: ""
        payload = {
            "mode": "formal",
            "requestId": "formal-yellow-pass-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-YELLOW-PASS",
            "documentType": "请示",
            "documentTitle": "测试",
        }
        parsed = {
            "reviewConclusion": "待确认",
            "riskSummary": "存在黄色提示。",
            "redCount": 0,
            "yellowCount": 1,
            "blueCount": 1,
            "details": [],
        }
        result = self.mod.persist_success(payload, parsed, 2, 1)
        self.assertEqual(result["routeDecision"], "pass_to_review")
        self.assertEqual(captured["routeDecision"], "pass_to_review")
        self.assertEqual(captured["returnModifyCount"], 1)

    def test_persist_success_applies_hard_rules_before_route_decision(self):
        env_names = (
            "YIDA_HARD_RULES_ENABLED",
            "YIDA_HARD_RULES_SHADOW_MODE",
        )
        old_env = {name: os.environ.get(name) for name in env_names}
        captured = {}
        try:
            os.environ["YIDA_HARD_RULES_ENABLED"] = "true"
            os.environ["YIDA_HARD_RULES_SHADOW_MODE"] = "false"
            self.mod.create_review_record = lambda *args, **kwargs: "FINST-HARD-RULE"
            self.mod.update_formal_success = lambda *args, **kwargs: ""

            def fake_complete_flow_task(payload, route_decision, remark):
                captured["routeDecision"] = route_decision
                return ""

            self.mod.safe_complete_flow_task = fake_complete_flow_task
            self.mod.notify_formal_review_result = lambda *args, **kwargs: ""
            self.mod.safe_write_flow_diagnostics = lambda *args, **kwargs: ""
            payload = {
                "mode": "formal",
                "requestId": "formal-hard-rule-001",
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-HARD-RULE",
                "documentType": "请示",
                "documentTitle": "关于采购设备的请示",
                "bodyText": "现申请采购设备。\n请领导审批！",
            }
            parsed = {
                "parseSuccess": True,
                "reviewConclusion": "通过",
                "riskSummary": "无风险",
                "redCount": 0,
                "yellowCount": 0,
                "blueCount": 0,
                "details": [],
            }

            result = self.mod.persist_success(payload, parsed, 1, 0)

            self.assertEqual(result["routeDecision"], "return_to_drafter")
            self.assertEqual(captured["routeDecision"], "return_to_drafter")
            self.assertEqual(parsed["redCount"], 1)
            self.assertEqual(parsed["details"][0]["rule"], "F5 文种专属结束语规范")
        finally:
            for name, value in old_env.items():
                restore_env(name, value)

    def test_persist_success_route_ignores_decision_item_result(self):
        captured = {}
        self.mod.create_review_record = lambda *args, **kwargs: "FINST-RECORD-DECISION-ROUTE"

        def fake_update_formal_success(payload, parsed, record_id, now_ms, review_count, return_modify_count):
            captured["returnModifyCount"] = return_modify_count
            return ""

        def fake_complete_flow_task(payload, route_decision, remark):
            captured["routeDecision"] = route_decision
            return ""

        self.mod.update_formal_success = fake_update_formal_success
        self.mod.safe_complete_flow_task = fake_complete_flow_task
        self.mod.notify_formal_review_result = lambda *args, **kwargs: ""
        self.mod.safe_write_flow_diagnostics = lambda *args, **kwargs: ""
        payload = {
            "mode": "formal",
            "requestId": "formal-decision-route-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-DECISION-ROUTE",
            "documentType": "请示",
            "documentTitle": "决策事项不影响流程路由",
        }
        parsed = {
            "reviewConclusion": "通过",
            "riskSummary": "未发现明显风险。",
            "redCount": 0,
            "yellowCount": 0,
            "blueCount": 0,
            "details": [],
        }
        decision = {
            "success": True,
            "enabled": True,
            "callSuccess": True,
            "parseSuccess": True,
            "decisionItems": [{"item": "数智化转型", "confidence": 0.1, "basis": "低置信度"}],
            "categoryNames": ["数智化转型"],
            "primaryCategory": "数智化转型",
            "decisionLevel": "核心决策",
            "manualReviewRequired": True,
        }
        result = self.mod.persist_success(payload, parsed, 1, 0, decision_item_result=decision)
        self.assertEqual(result["routeDecision"], "pass_to_review")
        self.assertEqual(captured["routeDecision"], "pass_to_review")
        self.assertEqual(captured["returnModifyCount"], 0)

    def test_persist_success_returns_when_red_count_positive(self):
        captured = {}
        self.mod.create_review_record = lambda *args, **kwargs: "FINST-RECORD-RED"

        def fake_update_formal_success(payload, parsed, record_id, now_ms, review_count, return_modify_count):
            captured["returnModifyCount"] = return_modify_count
            return ""

        def fake_complete_flow_task(payload, route_decision, remark):
            captured["routeDecision"] = route_decision
            return ""

        self.mod.update_formal_success = fake_update_formal_success
        self.mod.safe_complete_flow_task = fake_complete_flow_task
        self.mod.notify_formal_review_result = lambda *args, **kwargs: ""
        self.mod.safe_write_flow_diagnostics = lambda *args, **kwargs: ""
        payload = {
            "mode": "formal",
            "requestId": "formal-red-return-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-RED-RETURN",
            "documentType": "请示",
            "documentTitle": "测试",
        }
        parsed = {
            "reviewConclusion": "待确认",
            "riskSummary": "存在红色风险。",
            "redCount": 1,
            "yellowCount": 0,
            "blueCount": 0,
            "details": [],
        }
        result = self.mod.persist_success(payload, parsed, 2, 1)
        self.assertEqual(result["routeDecision"], "return_to_drafter")
        self.assertEqual(captured["routeDecision"], "return_to_drafter")
        self.assertEqual(captured["returnModifyCount"], 2)

    def test_formal_return_warning_responds_flow_pending_and_logs_warning(self):
        self.mod.hydrate_formal_payload = lambda payload: None
        self.mod.validate_payload = lambda payload: None
        self.mod.build_idempotent_result_if_done = lambda payload: None
        self.mod.get_review_counters = lambda payload: (1, 0)
        self.mod.safe_mark_formal_processing = lambda payload, review_count: ""
        self.mod.call_dingtalk_ai = lambda input_text, **kwargs: "AI OK"
        self.mod.parse_ai_review_text = lambda ai_text: {
            "parseSuccess": True,
            "reviewConclusion": "建议退回修改",
            "riskSummary": "needs return",
            "redCount": 1,
            "yellowCount": 0,
            "blueCount": 0,
            "details": [],
        }
        self.mod.create_review_record = lambda *args, **kwargs: "FINST-RECORD-PENDING"
        self.mod.update_formal_success = lambda *args, **kwargs: None
        self.mod.safe_complete_flow_task = lambda *args, **kwargs: "currentActivityId missing; flow task was not returned"
        self.mod.notify_formal_review_result = lambda *args, **kwargs: ""
        payload = {
            "mode": "formal",
            "runMode": "sync",
            "requestId": "formal-flow-pending-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-FLOW-PENDING",
        }
        context = FakeContext({"body": json.dumps(payload, ensure_ascii=False)})
        result = self.mod.main(context)
        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "flow_pending")
        self.assertEqual(result["routeDecision"], "return_to_drafter")
        self.assertEqual(result["flowActionStatus"], "pending")
        self.assertIn("currentActivityId missing", result["flowActionWarning"])
        self.assertTrue(any('"status": "warning"' in item for item in context.logs))
        self.assertTrue(any('"code": "return_to_drafter_pending"' in item for item in context.logs))

    def test_return_smoke_returns_warning_without_ai_review(self):
        self.mod.complete_flow_task = lambda *args, **kwargs: "return failed"
        payload = {
            "mode": "return_smoke",
            "requestId": "return-smoke-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "processInstanceId": "PROC-001",
            "taskId": "TASK-001",
            "targetActivityId": "sid-restartevent",
            "triggerUserId": "user001",
        }
        result = self.mod.main(FakeContext({"body": json.dumps(payload, ensure_ascii=False)}))
        self.assertFalse(result["success"])
        self.assertEqual(result["warning"], "return failed")

    def test_subtable_clear_smoke_success_stops_after_update_subtable(self):
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        table_field_id = fields["detailTable"]
        rows_by_read = [
            [{"rowId": "ROW-001", fields["detailIssueTitle"]: "上一轮问题"}],
            [],
        ]
        api_calls = []
        read_user_ids = []

        def forbidden(*args, **kwargs):
            raise AssertionError("subtable_clear_smoke must not call AI, flow, or review record side effects")

        def fake_fetch(payload, form_inst_id, table_id):
            self.assertEqual(form_inst_id, "FINST-SUBTABLE-CLEAR")
            self.assertEqual(table_id, table_field_id)
            read_user_ids.append(payload.get("userId"))
            return rows_by_read.pop(0)

        def fake_openapi(payload, method, url, body, action, access_token=None):
            api_calls.append({
                "method": method,
                "url": url,
                "body": body,
                "action": action,
                "accessToken": access_token,
            })
            return {"success": True}

        self.mod.fetch_subtable_clear_smoke_rows = fake_fetch
        self.mod.dingtalk_yida_write_openapi_context = lambda payload: (
            payload.get("appType"),
            payload.get("writeUserId"),
            "system-token",
            "access-token",
        )
        self.mod.dingtalk_yida_openapi_request = fake_openapi
        self.mod.call_dingtalk_ai = forbidden
        self.mod.complete_flow_task = forbidden
        self.mod.safe_complete_flow_task = forbidden
        self.mod.create_review_record = forbidden
        payload = {
            "mode": "subtable_clear_smoke",
            "requestId": "subtable-clear-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SUBTABLE-CLEAR",
            "tableFieldId": table_field_id,
            "writeUserId": "writer001",
            "verifyRetries": 1,
        }
        result = self.mod.main(FakeContext({"body": json.dumps(payload, ensure_ascii=False)}))
        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["winningStrategy"], "update_subtable_empty_array")
        self.assertEqual(result["beforeRowCount"], 1)
        self.assertEqual(result["finalRowCount"], 0)
        self.assertFalse(result["backgroundMode"])
        self.assertFalse(result["flowActionExecuted"])
        self.assertFalse(result["aiReviewExecuted"])
        self.assertFalse(result["reviewRecordWritten"])
        self.assertEqual(read_user_ids, ["writer001", "writer001"])
        self.assertEqual(len(api_calls), 1)
        self.assertEqual(api_calls[0]["method"], "POST")
        self.assertIn("/v2.0/yida/forms/updateSubTable", api_calls[0]["url"])
        self.assertEqual(api_calls[0]["action"], "subtableClearSmokeUpdateSubTable")
        self.assertEqual(api_calls[0]["body"]["userId"], "writer001")
        self.assertEqual(api_calls[0]["body"]["formInstanceId"], "FINST-SUBTABLE-CLEAR")
        self.assertEqual(api_calls[0]["body"]["tableFieldIds"], table_field_id)
        self.assertEqual(json.loads(api_calls[0]["body"]["updateFormDataJson"]), {table_field_id: []})
        self.assertEqual(len(result["strategyAttempts"]), 1)

    def test_subtable_clear_smoke_tries_main_put_when_subtable_update_keeps_rows(self):
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        table_field_id = fields["detailTable"]
        old_rows = [{"rowId": "ROW-001", fields["detailIssueTitle"]: "上一轮问题"}]
        rows_by_read = [old_rows, old_rows, []]
        api_calls = []

        def fake_fetch(payload, form_inst_id, table_id):
            return rows_by_read.pop(0)

        def fake_openapi(payload, method, url, body, action, access_token=None):
            api_calls.append({"method": method, "url": url, "body": body, "action": action})
            return {"success": True}

        self.mod.fetch_subtable_clear_smoke_rows = fake_fetch
        self.mod.dingtalk_yida_write_openapi_context = lambda payload: (
            payload.get("appType"),
            payload.get("writeUserId"),
            "system-token",
            "access-token",
        )
        self.mod.dingtalk_yida_openapi_request = fake_openapi
        self.mod.call_dingtalk_ai = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("AI must not run"))
        self.mod.complete_flow_task = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("flow must not run"))
        self.mod.create_review_record = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("record must not run"))
        payload = {
            "mode": "subtable_clear_smoke",
            "requestId": "subtable-clear-main-put-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SUBTABLE-CLEAR",
            "tableFieldId": table_field_id,
            "writeUserId": "writer001",
            "verifyRetries": 1,
        }
        result = self.mod.main(FakeContext({"body": json.dumps(payload, ensure_ascii=False)}))
        self.assertTrue(result["success"])
        self.assertEqual(result["winningStrategy"], "main_put_empty_array")
        self.assertEqual([call["action"] for call in api_calls], [
            "subtableClearSmokeUpdateSubTable",
            "subtableClearSmokeMainPut",
        ])
        self.assertEqual([call["method"] for call in api_calls], ["POST", "PUT"])
        self.assertIn("/v2.0/yida/forms/instances", api_calls[1]["url"])
        self.assertEqual(json.loads(api_calls[1]["body"]["updateFormDataJson"]), {table_field_id: []})
        self.assertEqual([attempt["finalRowCount"] for attempt in result["strategyAttempts"]], [1, 0])

    def test_subtable_clear_smoke_returns_structured_diagnostics_when_all_strategies_fail(self):
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        table_field_id = fields["detailTable"]
        old_rows = [{"rowId": "ROW-001", fields["detailIssueTitle"]: "上一轮问题"}]
        api_calls = []

        def fake_fetch(payload, form_inst_id, table_id):
            return old_rows

        def fake_openapi(payload, method, url, body, action, access_token=None):
            api_calls.append({"method": method, "url": url, "body": body, "action": action})
            return {"success": True}

        self.mod.fetch_subtable_clear_smoke_rows = fake_fetch
        self.mod.dingtalk_yida_write_openapi_context = lambda payload: (
            payload.get("appType"),
            payload.get("writeUserId"),
            "system-token",
            "access-token",
        )
        self.mod.dingtalk_yida_openapi_request = fake_openapi
        self.mod.call_dingtalk_ai = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("AI must not run"))
        self.mod.complete_flow_task = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("flow must not run"))
        self.mod.create_review_record = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("record must not run"))
        payload = {
            "mode": "subtable_clear_smoke",
            "requestId": "subtable-clear-failed-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SUBTABLE-CLEAR",
            "tableFieldId": table_field_id,
            "writeUserId": "writer001",
            "verifyRetries": 1,
        }
        result = self.mod.main(FakeContext({"body": json.dumps(payload, ensure_ascii=False)}))
        self.assertFalse(result["success"])
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["message"], "all subtable clear strategies failed")
        self.assertEqual(result["beforeRowCount"], 1)
        self.assertEqual(result["finalRowCount"], 1)
        self.assertFalse(result["backgroundMode"])
        self.assertFalse(result["flowActionExecuted"])
        self.assertFalse(result["aiReviewExecuted"])
        self.assertFalse(result["reviewRecordWritten"])
        self.assertGreaterEqual(len(result["strategyAttempts"]), 3)
        self.assertEqual(result["strategyAttempts"][0]["strategy"], "update_subtable_empty_array")
        self.assertEqual(result["strategyAttempts"][-1]["strategy"], "update_subtable_by_row_id_empty_rows")
        self.assertTrue(all(attempt["verifyAttempts"][0]["rowCount"] == 1 for attempt in result["strategyAttempts"]))
        self.assertEqual([call["action"] for call in api_calls], [
            "subtableClearSmokeUpdateSubTable",
            "subtableClearSmokeMainPut",
            "subtableClearSmokeMainPut",
            "subtableClearSmokeUpdateSubTable",
            "subtableClearSmokeUpdateSubTable",
            "subtableClearSmokeUpdateSubTableByRowId",
        ])

    def test_subtable_delete_rule_smoke_triggers_business_rule_and_verifies_zero_rows(self):
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        table_field_id = fields["detailTable"]
        trigger_field_id = fields["flowDiagnostics"]
        rows_by_read = [
            [{fields["detailIssueTitle"]: "上一轮问题"}],
            [],
        ]
        api_calls = []

        def forbidden(*args, **kwargs):
            raise AssertionError("subtable_delete_rule_smoke must not call AI, flow, or review record side effects")

        def fake_fetch(payload, form_inst_id, table_id):
            self.assertEqual(form_inst_id, "FINST-SUBTABLE-DELETE")
            self.assertEqual(table_id, table_field_id)
            return rows_by_read.pop(0)

        def fake_openapi(payload, method, url, body, action, access_token=None):
            api_calls.append({"method": method, "url": url, "body": body, "action": action})
            return {"result": ["FINST-SUBTABLE-DELETE"]}

        self.mod.fetch_subtable_clear_smoke_rows = fake_fetch
        self.mod.dingtalk_yida_write_openapi_context = lambda payload: (
            payload.get("appType"),
            payload.get("writeUserId"),
            "system-token",
            "access-token",
        )
        self.mod.dingtalk_yida_openapi_request = fake_openapi
        self.mod.call_dingtalk_ai = forbidden
        self.mod.complete_flow_task = forbidden
        self.mod.safe_complete_flow_task = forbidden
        self.mod.create_review_record = forbidden
        payload = {
            "mode": "subtable_delete_rule_smoke",
            "requestId": "subtable-delete-rule-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SUBTABLE-DELETE",
            "tableFieldId": table_field_id,
            "writeUserId": "writer001",
            "triggerFieldValue": "__DELETE_RULE_TEST__",
            "verifyRetries": 1,
        }
        result = self.mod.main(FakeContext({"body": json.dumps(payload, ensure_ascii=False)}))
        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["beforeRowCount"], 1)
        self.assertEqual(result["finalRowCount"], 0)
        self.assertEqual(result["triggerFieldId"], trigger_field_id)
        self.assertTrue(result["ruleRequired"])
        self.assertFalse(result["backgroundMode"])
        self.assertFalse(result["flowActionExecuted"])
        self.assertFalse(result["aiReviewExecuted"])
        self.assertFalse(result["reviewRecordWritten"])
        self.assertEqual(len(api_calls), 1)
        self.assertEqual(api_calls[0]["method"], "PUT")
        self.assertIn("/v1.0/yida/forms/instances/components", api_calls[0]["url"])
        self.assertEqual(api_calls[0]["action"], "subtableDeleteRuleSmokeTrigger")
        self.assertFalse(api_calls[0]["body"]["noExecuteExpression"])
        self.assertFalse(api_calls[0]["body"]["ignoreEmpty"])
        self.assertFalse(api_calls[0]["body"]["asynchronousExecution"])
        self.assertEqual(api_calls[0]["body"]["formInstanceIdList"], ["FINST-SUBTABLE-DELETE"])
        self.assertEqual(json.loads(api_calls[0]["body"]["updateFormDataJson"]), {
            trigger_field_id: "__DELETE_RULE_TEST__",
        })

    def test_subtable_delete_rule_smoke_returns_failure_when_rule_does_not_remove_rows(self):
        fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        table_field_id = fields["detailTable"]
        old_rows = [{fields["detailIssueTitle"]: "上一轮问题"}]

        def fake_fetch(payload, form_inst_id, table_id):
            return old_rows

        self.mod.fetch_subtable_clear_smoke_rows = fake_fetch
        self.mod.dingtalk_yida_write_openapi_context = lambda payload: (
            payload.get("appType"),
            payload.get("writeUserId"),
            "system-token",
            "access-token",
        )
        self.mod.dingtalk_yida_openapi_request = lambda *args, **kwargs: {"result": ["FINST-SUBTABLE-DELETE"]}
        self.mod.call_dingtalk_ai = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("AI must not run"))
        self.mod.complete_flow_task = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("flow must not run"))
        self.mod.create_review_record = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("record must not run"))
        payload = {
            "mode": "subtable_delete_rule_smoke",
            "requestId": "subtable-delete-rule-failed-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SUBTABLE-DELETE",
            "tableFieldId": table_field_id,
            "writeUserId": "writer001",
            "verifyRetries": 1,
        }
        result = self.mod.main(FakeContext({"body": json.dumps(payload, ensure_ascii=False)}))
        self.assertFalse(result["success"])
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["message"], "subtable delete business rule did not remove rows")
        self.assertEqual(result["beforeRowCount"], 1)
        self.assertEqual(result["finalRowCount"], 1)
        self.assertEqual(result["verifyAttempts"][0]["rowCount"], 1)
        self.assertTrue(result["ruleRequired"])
        self.assertFalse(result["aiReviewExecuted"])
        self.assertFalse(result["flowActionExecuted"])
        self.assertFalse(result["reviewRecordWritten"])

    def test_idempotent_result_skips_completed_formal_record(self):
        fields = self.mod.REVIEW_RECORD_FIELDS

        def fake_yida_get(app_type, path, params):
            return {
                "success": True,
                "result": {
                    "data": [
                        {
                            "formInstId": "FINST-RECORD-DONE",
                            "formData": {
                                fields["sourceFormUuid"]: self.mod.REQUEST_FORM_UUID,
                                fields["sourceInstanceId"]: "FINST-SOURCE-DONE",
                                fields["reviewStatus"]: "审查完成",
                                fields["reviewConclusion"]: "通过",
                                fields["riskSummary"]: "已审查",
                                fields["reviewCount"]: 1,
                                fields["redCount"]: 0,
                                fields["yellowCount"]: 0,
                                fields["blueCount"]: 0,
                            },
                        }
                    ]
                },
            }

        self.mod.yida_get = fake_yida_get
        payload = {
            "mode": "formal",
            "requestId": "formal-idempotent-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SOURCE-DONE",
        }
        result = self.mod.build_idempotent_result_if_done(payload)
        self.assertTrue(result["idempotent"])
        self.assertEqual(result["recordId"], "FINST-RECORD-DONE")
        self.assertEqual(result["reviewConclusion"], "通过")

    def test_idempotency_allows_next_review_after_drafter_modify(self):
        fields = self.mod.REVIEW_RECORD_FIELDS

        def fake_yida_get(app_type, path, params):
            return {
                "success": True,
                "result": {
                    "data": [
                        {
                            "formInstId": "FINST-RECORD-DONE",
                            "formData": {
                                fields["sourceFormUuid"]: self.mod.REQUEST_FORM_UUID,
                                fields["sourceInstanceId"]: "FINST-SOURCE-DONE",
                                fields["reviewStatus"]: "审查完成",
                                fields["reviewConclusion"]: "建议退回修改",
                                fields["reviewCount"]: 1,
                            },
                        }
                    ]
                },
            }

        self.mod.yida_get = fake_yida_get
        payload = {
            "mode": "formal",
            "requestId": "formal-idempotent-next-001",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SOURCE-DONE",
            "aiReviewCount": 1,
        }
        self.assertIsNone(self.mod.build_idempotent_result_if_done(payload))

    def test_source_form_data_hydrates_review_counters(self):
        fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]
        payload = {}
        form_data = {
            fields["documentTitle"]: "Title",
            fields["summary"]: "Summary",
            fields["documentNo"]: "DOC-001",
            fields["bodyRichText"]: "Body",
            fields["reviewCount"]: 2,
            fields["returnModifyCount"]: 1,
        }
        self.mod.apply_source_form_data(payload, form_data, fields)
        self.assertEqual(payload["aiReviewCount"], 2)
        self.assertEqual(payload["reviewCount"], 2)
        self.assertEqual(payload["aiReturnModifyCount"], 1)
        self.assertEqual(payload["returnModifyCount"], 1)

    def test_source_form_data_hydrates_initiator_and_department_from_id_companions(self):
        fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]
        payload = {}
        form_data = {
            fields["documentTitle"]: "Title",
            fields["summary"]: "Summary",
            fields["documentNo"]: "DOC-001",
            fields["bodyRichText"]: "Body",
            fields["drafter"]: ["Display Name"],
            fields["drafter"] + "_id": ["user-001"],
            fields["drafterDepartment"]: ["中国区经营中心-客户管理处"],
            fields["drafterDepartment"] + "_id": ["dept-001"],
        }
        self.mod.apply_source_form_data(payload, form_data, fields)
        self.assertEqual(payload["initiatorUserId"], "user-001")
        self.assertEqual(payload["initiatorName"], "Display Name")
        self.assertEqual(payload["initiatorDeptId"], "dept-001")
        self.assertEqual(payload["initiatorDeptName"], "中国区经营中心")

    def test_source_form_data_missing_department_only_adds_warning(self):
        fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]
        payload = {}
        form_data = {
            fields["documentTitle"]: "Title",
            fields["summary"]: "Summary",
            fields["documentNo"]: "DOC-001",
            fields["bodyRichText"]: "Body",
            fields["drafter"] + "_id": ["user-001"],
        }
        self.mod.apply_source_form_data(payload, form_data, fields)
        self.assertEqual(payload["initiatorUserId"], "user-001")
        self.assertFalse(payload.get("initiatorDeptId"))
        self.assertTrue(any("initiator_department_missing" in item for item in payload["_warnings"]))

    def test_normalize_top_level_department_supports_common_path_separators(self):
        self.assertEqual(
            self.mod.normalize_top_level_department("中国区经营中心-客户管理处"),
            "中国区经营中心",
        )
        self.assertEqual(
            self.mod.normalize_top_level_department("中国区经营中心／客户管理处"),
            "中国区经营中心",
        )
        self.assertEqual(self.mod.normalize_top_level_department("中国区经营中心"), "中国区经营中心")

    def test_source_form_data_hydrates_existing_ai_writeback_state(self):
        source_fields = self.mod.FORM_SOURCE_FIELDS[self.mod.REQUEST_FORM_UUID]
        ai_fields = self.mod.FORM_FIELD_MAPS[self.mod.REQUEST_FORM_UUID]
        payload = {
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "documentType": "请示",
        }
        form_data = {
            source_fields["documentTitle"]: "Title",
            source_fields["summary"]: "Summary",
            source_fields["bodyRichText"]: "Body",
            ai_fields["conclusion"]: "建议退回修改",
            ai_fields["riskSummary"]: "上一轮摘要",
            ai_fields["recordId"]: "REC-OLD",
            ai_fields["detailTable"]: [{"rowId": "ROW-001", ai_fields["detailIssueTitle"]: "上一轮问题"}],
        }
        self.mod.apply_source_form_data(payload, form_data, source_fields)
        self.assertTrue(self.mod.source_ai_has_existing_result(payload))
        self.assertEqual(payload["_sourceAiWritebackState"]["conclusion"], "建议退回修改")
        self.assertEqual(payload["_sourceAiDetailRows"][0]["rowId"], "ROW-001")

    def test_formal_timestamp_submit_request_bypasses_old_review_when_count_lte_two(self):
        fields = self.mod.REVIEW_RECORD_FIELDS

        def fake_yida_get(app_type, path, params):
            return {
                "success": True,
                "result": {
                    "data": [
                        {
                            "formInstId": "FINST-RECORD-DONE",
                            "formData": {
                                fields["sourceFormUuid"]: self.mod.REQUEST_FORM_UUID,
                                fields["sourceInstanceId"]: "FINST-SOURCE-DONE",
                                fields["reviewStatus"]: "done",
                                fields["reviewConclusion"]: "return",
                                fields["reviewCount"]: 3,
                            },
                        }
                    ]
                },
            }

        self.mod.yida_get = fake_yida_get
        payload = {
            "mode": "formal",
            "requestId": "formal-FINST-SOURCE-DONE-1780579999000",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SOURCE-DONE",
            "aiReviewCount": 2,
        }
        self.assertTrue(self.mod.should_force_formal_submit_review(payload))
        self.assertIsNone(self.mod.build_idempotent_result_if_done(payload))

    def test_submit_success_trigger_bypasses_old_review_idempotency(self):
        fields = self.mod.REVIEW_RECORD_FIELDS

        def fake_yida_get(app_type, path, params):
            return {
                "success": True,
                "result": {
                    "data": [
                        {
                            "formInstId": "FINST-RECORD-DONE",
                            "formData": {
                                fields["sourceFormUuid"]: self.mod.REQUEST_FORM_UUID,
                                fields["sourceInstanceId"]: "FINST-SOURCE-DONE",
                                fields["reviewStatus"]: "done",
                                fields["reviewConclusion"]: "return",
                                fields["reviewCount"]: 1,
                            },
                        }
                    ]
                },
            }

        self.mod.yida_get = fake_yida_get
        payload = {
            "mode": "formal",
            "requestId": "formal-FINST-SOURCE-DONE-1780000000000",
            "reviewTrigger": "submit_success",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SOURCE-DONE",
        }
        self.assertIsNone(self.mod.build_idempotent_result_if_done(payload))

    def test_process_connector_trigger_bypasses_old_review_idempotency(self):
        self.mod.yida_get = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("submit connector trigger must not query old review for idempotency")
        )
        payload = {
            "mode": "formal",
            "requestId": "formal-FINST-SOURCE-DONE",
            "triggerSource": "yida_process_connector",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SOURCE-DONE",
            "aiReviewCount": 1,
        }
        self.assertEqual(self.mod.formal_force_review_reason(payload), "yida_process_connector")
        self.assertTrue(self.mod.should_force_formal_submit_review(payload))
        self.assertIsNone(self.mod.build_idempotent_result_if_done(payload))

    def test_resubmit_trigger_bypasses_old_review_idempotency(self):
        self.mod.yida_get = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("resubmit trigger must not query old review for idempotency")
        )
        payload = {
            "mode": "formal",
            "requestId": "formal-FINST-SOURCE-DONE",
            "reviewTrigger": "resubmit",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SOURCE-DONE",
            "aiReviewCount": 5,
        }
        self.assertEqual(self.mod.formal_force_review_reason(payload), "resubmit")
        self.assertTrue(self.mod.should_force_formal_submit_review(payload))
        self.assertIsNone(self.mod.build_idempotent_result_if_done(payload))

    def test_idempotency_log_detail_reports_force_review_reason(self):
        payload = {
            "mode": "formal",
            "requestId": "formal-FINST-SOURCE-DONE-1780000000000",
            "triggerSource": "process_connector",
            "aiReviewCount": 2,
        }
        detail = self.mod.idempotency_log_detail(payload)
        self.assertTrue(detail["forceReview"])
        self.assertEqual(detail["forceReviewReason"], "process_connector")
        self.assertEqual(detail["currentReviewCount"], 2)

    def test_background_process_connector_reaches_ai_even_with_old_review(self):
        ai_calls = []
        self.mod.hydrate_formal_payload = lambda payload: None
        self.mod.yida_get = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("process connector review must not reuse old idempotent record")
        )
        self.mod.call_dingtalk_ai = lambda input_text, **kwargs: ai_calls.append(input_text) or (
            "【审查结论】\n通过\n\n"
            "【风险摘要】\n无明显风险。\n\n"
            "【风险统计】\n红色风险：0项\n黄色预警：0项\n蓝色提示：0项\n\n"
            "【审查明细】\n"
        )
        self.mod.persist_success = lambda payload, parsed, review_count, return_modify_count: {
            "success": True,
            "status": "completed",
            "routeDecision": "pass_to_review",
            "reviewConclusion": parsed["reviewConclusion"],
            "warnings": [],
        }
        self.mod.handle_failure = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("background review should not enter failure handler")
        )
        payload = {
            "mode": "formal",
            "requestId": "formal-process-connector-bg-1780000000000",
            "triggerSource": "yida_process_connector",
            "appType": self.mod.APP_TYPE_DEFAULT,
            "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
            "sourceFormInstId": "FINST-SOURCE-DONE",
            "documentType": "请示",
            "documentTitle": "重新提交测试",
            "bodyText": "重新提交后的正文。",
            "triggerUserId": "user001",
            "aiReviewCount": 1,
        }
        self.mod.background_review_job(payload, 2, 1)
        self.assertEqual(len(ai_calls), 1)

    def test_background_decision_item_failure_does_not_block_document_review(self):
        old_enabled = os.environ.get("DECISION_ITEM_AI_ENABLED")
        old_api_key = os.environ.get("DEAP_AI_API_KEY")
        old_union_id = os.environ.get("DEAP_AI_UNION_ID")
        try:
            os.environ["DECISION_ITEM_AI_ENABLED"] = "true"
            os.environ["DEAP_AI_API_KEY"] = "deap-key"
            os.environ["DEAP_AI_UNION_ID"] = "union-env"
            ai_calls = []
            captured = {}
            self.mod.hydrate_formal_payload = lambda payload: None
            self.mod.build_idempotent_result_if_done = lambda payload: None
            self.mod.call_decision_item_assistant = lambda payload, ai_input_text: (_ for _ in ()).throw(
                self.mod.ReviewError("DECISION_DOWN", "decision assistant down")
            )
            self.mod.call_dingtalk_ai = lambda input_text, **kwargs: ai_calls.append(input_text) or (
                "【审查结论】\n通过\n\n"
                "【风险摘要】\n无明显风险。\n\n"
                "【风险统计】\n红色风险：0项\n黄色预警：0项\n蓝色提示：0项\n\n"
                "【审查明细】\n"
            )

            def fake_persist(payload, parsed, review_count, return_modify_count):
                captured["decision"] = payload.get("_decisionItemResult")
                return {
                    "success": True,
                    "status": "completed",
                    "routeDecision": "pass_to_review",
                    "reviewConclusion": parsed["reviewConclusion"],
                    "warnings": [],
                }

            self.mod.persist_success = fake_persist
            self.mod.handle_failure = lambda *args, **kwargs: (_ for _ in ()).throw(
                AssertionError("decision item failure must not enter failure handler")
            )
            payload = {
                "mode": "formal",
                "requestId": "formal-decision-fail-bg-001",
                "triggerSource": "yida_process_connector",
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-DECISION-FAIL",
                "documentType": "请示",
                "documentTitle": "决策识别失败降级测试",
                "bodyText": "正文",
                "triggerUserId": "user001",
            }
            self.mod.background_review_job(payload, 1, 0)
            self.assertEqual(len(ai_calls), 1)
            self.assertFalse(captured["decision"]["success"])
            self.assertEqual(captured["decision"]["errorCode"], "DECISION_DOWN")
        finally:
            restore_env("DECISION_ITEM_AI_ENABLED", old_enabled)
            restore_env("DEAP_AI_API_KEY", old_api_key)
            restore_env("DEAP_AI_UNION_ID", old_union_id)

    def test_long_document_plan_covers_full_body_with_safe_overlapping_chunks(self):
        body = (
            "HEAD-RISK：开头金额10万元。\n"
            + ("第一章 项目背景\n" + "背景说明内容。" * 650 + "\n")
            + ("第二章 执行方案\n" + "执行方案内容。" * 2100 + "\n")
            + "MIDDLE-RISK：中部日期为2026年8月1日。\n"
            + ("第三章 审批安排\n" + "审批安排内容。" * 2100 + "\n")
            + "TAIL-RISK：尾部主体为测试公司。"
        )
        self.assertGreaterEqual(len(body), 15000)
        self.assertLessEqual(len(body), 50000)
        payload = {
            "documentType": "报告",
            "documentTitle": "长公文分片测试",
            "summary": "验证头中尾风险完整覆盖",
            "bodyText": body,
            "attachmentTitles": [{"fileName": "测试附件.pdf"}],
        }

        plan = self.mod.build_review_execution_plan(payload)

        self.assertEqual(plan["reviewMode"], "chunked")
        self.assertGreater(len(plan["chunks"]), 1)
        self.assertLessEqual(len(plan["chunks"]), 8)
        self.assertTrue(all(len(chunk["input"]) <= 9000 for chunk in plan["chunks"]))
        self.assertEqual(plan["chunks"][0]["coreStart"], 0)
        self.assertEqual(plan["chunks"][-1]["coreEnd"], len(body))
        self.assertEqual(
            "".join(body[chunk["coreStart"]:chunk["coreEnd"]] for chunk in plan["chunks"]),
            body,
        )
        self.assertTrue(any("HEAD-RISK" in chunk["input"] for chunk in plan["chunks"]))
        self.assertTrue(any("MIDDLE-RISK" in chunk["input"] for chunk in plan["chunks"]))
        self.assertTrue(any("TAIL-RISK" in chunk["input"] for chunk in plan["chunks"]))
        for previous, current in zip(plan["chunks"], plan["chunks"][1:]):
            self.assertEqual(previous["coreEnd"], current["coreStart"])
            shared_context = previous["contextEnd"] - current["contextStart"]
            self.assertEqual(shared_context, 600)

    def test_fifty_thousand_character_document_fits_within_eight_safe_chunks(self):
        payload = {
            "documentType": "会议纪要",
            "documentTitle": "五万字上限测试",
            "summary": "上限测试",
            "bodyText": "甲" * 50000,
        }
        plan = self.mod.build_review_execution_plan(payload)
        self.assertEqual(plan["reviewMode"], "chunked")
        self.assertLessEqual(len(plan["chunks"]), 8)
        self.assertTrue(all(len(chunk["input"]) <= 9000 for chunk in plan["chunks"]))
        self.assertEqual(plan["chunks"][-1]["coreEnd"], 50000)
        retry_input = self.mod.build_ai_parse_retry_input(
            plan["chunks"][0]["input"],
            {"jsonLikelyTruncated": True},
        )
        self.assertLessEqual(len(retry_input), 9000)
        self.assertIn(plan["chunks"][0]["input"], retry_input)
        decision_input = self.mod.build_decision_item_payload(
            payload,
            self.mod.build_decision_item_context(payload, plan),
        )
        self.assertLessEqual(len(decision_input), 9000)
        parsed_chunks = [
            {
                "documentSummary": "片段摘要" * 20,
                "details": [],
            }
            for _chunk in plan["chunks"]
        ]
        global_input = self.mod.build_global_review_input(
            payload,
            plan,
            parsed_chunks,
            {"details": []},
        )
        self.assertLessEqual(len(global_input), 9000)

        payload["bodyText"] += "乙"
        with self.assertRaises(self.mod.ReviewError) as captured:
            self.mod.build_review_execution_plan(payload)
        self.assertEqual(captured.exception.code, "AI_DOCUMENT_TOO_LARGE")

    def test_chunk_merge_deduplicates_overlap_and_keeps_highest_risk(self):
        yellow = {
            "issueTitle": "金额前后不一致",
            "riskLevel": "黄色预警",
            "rule": "F2",
            "location": "第二章",
            "originalSnippet": "合同金额为10万元",
            "description": "金额需核对",
            "suggestion": "请核对",
            "handleType": "人工确认",
        }
        red = dict(yellow)
        red.update({
            "riskLevel": "红色风险",
            "description": "合同与预算金额冲突，影响审批决策",
            "suggestion": "统一金额后重新履行审批",
        })

        merged, deduplicated = self.mod.merge_chunk_review_results(
            {"summary": "测试摘要"},
            [
                {"parseSuccess": True, "details": [yellow], "documentSummary": "片段一"},
                {"parseSuccess": True, "details": [red], "documentSummary": "片段二"},
            ],
            {},
        )

        self.assertEqual(deduplicated, 1)
        self.assertEqual(len(merged["details"]), 1)
        self.assertEqual(merged["details"][0]["riskLevel"], "红色风险")
        self.assertEqual(merged["redCount"], 1)
        self.assertEqual(merged["yellowCount"], 0)

    def test_chunk_pipeline_adds_cross_chunk_conflict_and_records_diagnostics(self):
        payload = {
            "documentTitle": "跨段一致性测试",
            "documentType": "请示",
            "summary": "测试摘要",
            "bodyText": "第一段金额10万元。第二段金额20万元。",
        }
        plan = {
            "reviewMode": "chunked",
            "originalInputChars": 10000,
            "originalBodyChars": len(payload["bodyText"]),
            "safeInputChars": 9000,
            "outline": "第一段；第二段",
            "globalFacts": "金额10万元；金额20万元",
            "chunks": [
                {"index": 1, "count": 2, "input": "chunk-one"},
                {"index": 2, "count": 2, "input": "chunk-two"},
            ],
        }
        parsed_chunks = iter([
            ("response-one", {
                "parseSuccess": True,
                "documentSummary": "片段一",
                "details": [{
                    "issueTitle": "日期缺少年份",
                    "riskLevel": "蓝色提示",
                    "rule": "B1",
                    "location": "第一段",
                    "originalSnippet": "8月1日",
                    "description": "日期不完整",
                    "suggestion": "补充年份",
                    "handleType": "修改",
                }],
            }),
            ("response-two", {
                "parseSuccess": True,
                "documentSummary": "片段二",
                "details": [],
            }),
        ])
        global_detail = {
            "issueTitle": "跨章节金额冲突",
            "riskLevel": "红色风险",
            "rule": "F2",
            "location": "第一段/第二段",
            "originalSnippet": "10万元/20万元",
            "description": "同一事项金额前后不一致",
            "suggestion": "核对并统一金额",
            "handleType": "人工确认",
        }
        self.mod.build_review_execution_plan = lambda _payload: plan
        self.mod.call_decision_item_assistant_safely = lambda *_args, **_kwargs: {
            "success": False,
            "errorCode": "DECISION_DOWN",
        }
        self.mod.call_and_parse_ai_review = lambda *_args, **_kwargs: next(parsed_chunks)
        self.mod.call_and_parse_global_review = lambda *_args, **_kwargs: (
            "global-response",
            {
                "parseSuccess": True,
                "documentSummary": "全局摘要",
                "details": [global_detail],
            },
        )

        result = self.mod.run_ai_review_pipeline(payload)

        self.assertTrue(result["parseSuccess"])
        self.assertEqual(result["documentSummary"], "全局摘要")
        self.assertEqual(len(result["details"]), 2)
        self.assertEqual(result["redCount"], 1)
        diagnostics = payload["_sourceDiagnostics"]["chunking"]
        self.assertEqual(diagnostics["successfulChunkCount"], 2)
        self.assertTrue(diagnostics["globalValidationSuccess"])
        self.assertEqual(diagnostics["failedChunkIndex"], 0)

    def test_chunk_pipeline_global_review_failure_discards_partial_result(self):
        payload = {
            "documentTitle": "全局复核失败测试",
            "documentType": "通知",
            "bodyText": "正文",
        }
        plan = {
            "reviewMode": "chunked",
            "originalInputChars": 10000,
            "originalBodyChars": 2,
            "safeInputChars": 9000,
            "outline": "",
            "globalFacts": "",
            "chunks": [
                {"index": 1, "count": 1, "input": "chunk-one"},
            ],
        }
        self.mod.build_review_execution_plan = lambda _payload: plan
        self.mod.call_decision_item_assistant_safely = lambda *_args, **_kwargs: {}
        self.mod.call_and_parse_ai_review = lambda *_args, **_kwargs: (
            "response-one",
            {"parseSuccess": True, "documentSummary": "片段摘要", "details": []},
        )
        self.mod.call_and_parse_global_review = lambda *_args, **_kwargs: (
            "bad-global-response",
            {
                "parseSuccess": False,
                "errorCode": "AI_GLOBAL_JSON_INVALID",
                "errorMessage": "invalid global JSON",
            },
        )

        with self.assertRaises(self.mod.ReviewError) as captured:
            self.mod.run_ai_review_pipeline(payload)

        self.assertEqual(captured.exception.code, "AI_GLOBAL_REVIEW_FAILED")
        diagnostics = payload["_sourceDiagnostics"]["chunking"]
        self.assertEqual(diagnostics["successfulChunkCount"], 1)
        self.assertFalse(diagnostics["globalValidationSuccess"])

    def test_chunk_call_exception_records_failed_chunk_and_stops(self):
        payload = {
            "documentTitle": "分片调用异常测试",
            "documentType": "通报",
            "bodyText": "正文",
        }
        plan = {
            "reviewMode": "chunked",
            "originalInputChars": 10000,
            "originalBodyChars": 2,
            "safeInputChars": 9000,
            "outline": "",
            "globalFacts": "",
            "chunks": [
                {"index": 1, "count": 2, "input": "chunk-one"},
                {"index": 2, "count": 2, "input": "chunk-two"},
            ],
        }
        calls = []
        self.mod.build_review_execution_plan = lambda _payload: plan
        self.mod.call_decision_item_assistant_safely = lambda *_args, **_kwargs: {}

        def fake_call(input_text, **_kwargs):
            calls.append(input_text)
            if input_text == "chunk-two":
                raise self.mod.ReviewError("DEAP_AI_TIMEOUT", "timeout")
            return "response-one", {
                "parseSuccess": True,
                "documentSummary": "片段摘要",
                "details": [],
            }

        self.mod.call_and_parse_ai_review = fake_call
        self.mod.call_and_parse_global_review = lambda *_args, **_kwargs: (
            _ for _ in ()
        ).throw(AssertionError("global review must not run after a chunk failure"))

        with self.assertRaises(self.mod.ReviewError):
            self.mod.run_ai_review_pipeline(payload)

        self.assertEqual(calls, ["chunk-one", "chunk-two"])
        diagnostics = payload["_sourceDiagnostics"]["chunking"]
        self.assertEqual(diagnostics["successfulChunkCount"], 1)
        self.assertEqual(diagnostics["failedChunkIndex"], 2)
        self.assertFalse(diagnostics["globalValidationRun"])

    def test_decision_item_request_uses_bounded_relevant_context(self):
        body = (
            "申请审议采购预算100万元，拟于2026年8月1日执行。"
            + "普通背景材料不属于决策事项。" * 1800
            + "同意按合同约定付款。"
        )
        payload = {
            "documentType": "请示",
            "documentTitle": "采购预算请示",
            "summary": "申请审议采购预算",
            "bodyText": body,
        }
        plan = self.mod.build_review_execution_plan(payload)
        context = self.mod.build_decision_item_context(payload, plan)
        request_text = self.mod.build_decision_item_payload(payload, context)

        self.assertLessEqual(len(request_text), 9000)
        self.assertIn("申请审议采购预算100万元", request_text)
        self.assertIn("同意按合同约定付款", request_text)
        self.assertNotIn(body, request_text)
        self.assertNotIn("<document_data>", request_text)

    def test_technical_failure_routes_forward_without_incrementing_return_count(self):
        old_write_enabled = os.environ.get("YIDA_WRITE_ENABLED")
        captured = {}
        try:
            os.environ["YIDA_WRITE_ENABLED"] = "true"
            self.mod.get_review_counters = lambda _payload: (3, 2)
            self.mod.create_review_record = lambda *_args, **_kwargs: "FINST-FAILURE-RECORD"

            def fake_update(payload, parsed, review_count, return_modify_count):
                captured["reviewCount"] = review_count
                captured["returnModifyCount"] = return_modify_count
                return ""

            self.mod.update_formal_failure = fake_update
            self.mod.safe_complete_flow_task = lambda payload, route, remark: (
                captured.update({"route": route, "remark": remark}) or ""
            )
            self.mod.notify_formal_review_result = lambda *_args, **_kwargs: ""
            self.mod.safe_write_flow_diagnostics = lambda *_args, **_kwargs: ""
            payload = {
                "mode": "formal",
                "requestId": "formal-manual-review-001",
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-MANUAL-001",
            }

            result = self.mod.handle_failure(
                FakeContext({}),
                payload,
                payload["requestId"],
                self.mod.ReviewError("AI_TIMEOUT", "AI timeout"),
            )

            self.assertFalse(result["success"])
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["routeDecision"], "manual_review")
            self.assertEqual(result["flowActionStatus"], "completed")
            self.assertEqual(captured["route"], "manual_review")
            self.assertEqual(captured["returnModifyCount"], 2)
        finally:
            restore_env("YIDA_WRITE_ENABLED", old_write_enabled)

    def test_manual_review_flow_failure_is_pending_and_never_changes_to_return(self):
        old_write_enabled = os.environ.get("YIDA_WRITE_ENABLED")
        try:
            os.environ["YIDA_WRITE_ENABLED"] = "true"
            self.mod.get_review_counters = lambda _payload: (1, 0)
            self.mod.create_review_record = lambda *_args, **_kwargs: "FINST-FAILURE-PENDING"
            self.mod.update_formal_failure = lambda *_args, **_kwargs: ""
            self.mod.safe_complete_flow_task = lambda payload, route, remark: (
                "executeTask failed at current node"
            )
            self.mod.notify_formal_review_result = lambda *_args, **_kwargs: ""
            self.mod.safe_write_flow_diagnostics = lambda *_args, **_kwargs: ""

            result = self.mod.handle_failure(
                FakeContext({}),
                {
                    "mode": "formal",
                    "requestId": "formal-manual-pending-001",
                    "sourceFormUuid": self.mod.REPORT_FORM_UUID,
                    "sourceFormInstId": "FINST-MANUAL-PENDING",
                },
                "formal-manual-pending-001",
                self.mod.ReviewError("AI_PARSE_FAILED", "invalid response"),
            )

            self.assertEqual(result["status"], "flow_pending")
            self.assertEqual(result["routeDecision"], "manual_review")
            self.assertEqual(result["flowActionStatus"], "pending")
            self.assertIn("executeTask failed", result["flowActionWarning"])
        finally:
            restore_env("YIDA_WRITE_ENABLED", old_write_enabled)

    def test_failure_writeback_error_does_not_prevent_manual_forward_action(self):
        old_write_enabled = os.environ.get("YIDA_WRITE_ENABLED")
        captured = {}
        try:
            os.environ["YIDA_WRITE_ENABLED"] = "true"
            self.mod.get_review_counters = lambda _payload: (2, 1)
            self.mod.create_review_record = lambda *_args, **_kwargs: (_ for _ in ()).throw(
                self.mod.ReviewError("WRITE_FAILED", "record unavailable")
            )
            self.mod.update_formal_failure = lambda *_args, **_kwargs: (_ for _ in ()).throw(
                self.mod.ReviewError("WRITE_FAILED", "source unavailable")
            )
            self.mod.safe_complete_flow_task = lambda payload, route, remark: (
                captured.update({"route": route}) or ""
            )
            self.mod.notify_formal_review_result = lambda *_args, **_kwargs: ""
            self.mod.safe_write_flow_diagnostics = lambda *_args, **_kwargs: ""

            result = self.mod.handle_failure(
                FakeContext({}),
                {
                    "mode": "formal",
                    "requestId": "formal-writeback-error-forward-001",
                },
                "formal-writeback-error-forward-001",
                self.mod.ReviewError("AI_TIMEOUT", "timeout"),
            )

            self.assertEqual(captured["route"], "manual_review")
            self.assertEqual(result["flowActionStatus"], "completed")
            self.assertTrue(any("writeback failed" in item for item in result["warnings"]))
        finally:
            restore_env("YIDA_WRITE_ENABLED", old_write_enabled)

    def test_complete_flow_task_manual_review_uses_forward_action(self):
        old_write_enabled = os.environ.get("YIDA_WRITE_ENABLED")
        try:
            os.environ["YIDA_WRITE_ENABLED"] = "true"
            captured = {}
            self.mod.resolve_current_todo_context = lambda payload, validate=False: {
                "taskId": "TASK-MANUAL-001",
            }
            self.mod.return_flow_task = lambda *_args, **_kwargs: (_ for _ in ()).throw(
                AssertionError("manual review must not restart the process")
            )
            self.mod.execute_pass_flow_task = lambda payload, route, remark, todo: (
                captured.update({"route": route, "remark": remark, "todo": todo}) or ""
            )

            result = self.mod.complete_flow_task(
                {"mode": "formal"},
                "manual_review",
                "转人工审核",
            )

            self.assertEqual(result, "")
            self.assertEqual(captured["route"], "manual_review")
            self.assertEqual(captured["todo"]["taskId"], "TASK-MANUAL-001")
        finally:
            restore_env("YIDA_WRITE_ENABLED", old_write_enabled)

    def test_execute_pass_flow_task_preserves_manual_review_in_remark_and_diagnostics(self):
        captured = {}
        self.mod.dingtalk_yida_flow_action_context = lambda _payload: (
            self.mod.APP_TYPE_DEFAULT,
            "digital-worker-001",
            "system-token",
            "access-token",
        )

        def fake_openapi_request(payload, method, url, body, action, access_token):
            captured.update({
                "body": body,
                "action": action,
            })
            return {"success": True}

        self.mod.dingtalk_yida_openapi_request = fake_openapi_request
        self.mod.verify_execute_task_effect = lambda *_args, **_kwargs: "changed"
        payload = {
            "processInstanceId": "PROC-MANUAL-001",
            "taskId": "93082917842",
            "triggerUserId": "digital-worker-001",
            "flowTaskUserId": "digital-worker-001",
        }

        warning = self.mod.execute_pass_flow_task(
            payload,
            "manual_review",
            "AI技术异常，转下一人工审核节点处理",
        )

        self.assertEqual(warning, "")
        self.assertEqual(captured["action"], "executeTask")
        self.assertIn("routeDecision=manual_review", captured["body"]["remark"])
        latest = next(
            item
            for item in reversed(payload["_restartAttempts"])
            if item.get("stage") == "executeTask.latest"
        )
        self.assertEqual(latest["routeDecision"], "manual_review")

    def test_idempotent_failed_record_preserves_manual_review_failure(self):
        fields = self.mod.REVIEW_RECORD_FIELDS
        self.mod.formal_force_review_reason = lambda _payload: ""
        self.mod.find_existing_formal_review_record = lambda _payload: {
            "formInstId": "FINST-FAILED-RECORD",
            "formData": {
                fields["reviewStatus"]: "审查失败",
                fields["reviewConclusion"]: "待确认",
                fields["riskSummary"]: "AI技术异常，请人工审核",
                fields["redCount"]: 0,
                fields["yellowCount"]: 0,
                fields["blueCount"]: 0,
            },
        }
        result = self.mod.build_idempotent_result_if_done({
            "mode": "formal",
            "requestId": "formal-idempotent-failed-001",
        })
        self.assertFalse(result["success"])
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["routeDecision"], "manual_review")
        self.assertEqual(result["flowActionStatus"], "not_attempted")

    def test_submit_success_waits_for_flow_task_context(self):
        calls = []
        old_sleep = self.mod.time.sleep
        try:
            self.mod.time.sleep = lambda _seconds: None

            def fake_resolve(payload, require_activity):
                calls.append(require_activity)
                if len(calls) == 2:
                    payload["processInstanceId"] = "PROC-SUBMIT-SUCCESS"
                    payload["taskId"] = "88598546041"
                    payload["currentActivityId"] = "node_ai_review"
                    payload["flowTaskUserId"] = "approver-submit-success"

            self.mod.resolve_official_process_context = fake_resolve
            payload = {
                "reviewTrigger": "submit_success",
                "flowContextWaitAttempts": 2,
                "flowContextWaitDelaySeconds": 0,
                "appType": self.mod.APP_TYPE_DEFAULT,
                "sourceFormUuid": self.mod.REQUEST_FORM_UUID,
                "sourceFormInstId": "FINST-SUBMIT-SUCCESS",
            }
            self.mod.ensure_flow_runtime_context(payload, True)
            self.assertEqual(calls, [True, True])
            self.assertEqual(payload["processInstanceId"], "PROC-SUBMIT-SUCCESS")
            self.assertEqual(payload["taskId"], "88598546041")
            self.assertEqual(payload["currentActivityId"], "node_ai_review")
            self.assertEqual(payload["flowTaskUserId"], "approver-submit-success")
            attempts = payload.get("_restartAttempts") or []
            self.assertTrue(any(item.get("stage") == "flowContextWait" for item in attempts))
        finally:
            self.mod.time.sleep = old_sleep

    def test_dingtalk_token_uses_orgapp_gettoken_and_caches_by_app(self):
        captured = []
        old_client_id = os.environ.get("DINGTALK_CLIENT_ID")
        old_client_secret = os.environ.get("DINGTALK_CLIENT_SECRET")
        old_enabled = os.environ.get("DINGTALK_ORGAPP_TOKEN_ENABLED")
        try:
            os.environ["DINGTALK_CLIENT_ID"] = "app-key-001"
            os.environ["DINGTALK_CLIENT_SECRET"] = "app-secret-001"
            os.environ["DINGTALK_ORGAPP_TOKEN_ENABLED"] = "true"

            def fake_http_get(url, params=None, **kwargs):
                captured.append((url, params))
                return FakeResponse(200, {"errcode": 0, "access_token": "org-token-001", "expires_in": 7200})

            def fake_http_post(*args, **kwargs):
                raise AssertionError("oauth token endpoint should not be called")

            self.mod.http_get = fake_http_get
            self.mod.http_post = fake_http_post
            self.assertEqual(self.mod.get_dingtalk_access_token(), "org-token-001")
            self.assertEqual(self.mod.get_dingtalk_access_token(), "org-token-001")
            self.assertEqual(len(captured), 1)
            self.assertEqual(captured[0][0], "https://oapi.dingtalk.com/gettoken")
            self.assertEqual(captured[0][1]["appkey"], "app-key-001")
            self.assertEqual(captured[0][1]["appsecret"], "app-secret-001")
        finally:
            restore_env("DINGTALK_CLIENT_ID", old_client_id)
            restore_env("DINGTALK_CLIENT_SECRET", old_client_secret)
            restore_env("DINGTALK_ORGAPP_TOKEN_ENABLED", old_enabled)

    def test_form_instances_query_url_normalizes_host_without_scheme(self):
        old_query_url = os.environ.get("DINGTALK_YIDA_FORM_INSTANCES_QUERY_URL")
        old_base_url = os.environ.get("DINGTALK_WORKFLOW_API_BASE")
        try:
            os.environ["DINGTALK_YIDA_FORM_INSTANCES_QUERY_URL"] = "api.dingtalk.com/v1.0/yida/forms/instances/ids/query"
            os.environ["DINGTALK_WORKFLOW_API_BASE"] = "https://api.dingtalk.com"
            self.assertEqual(
                self.mod.resolve_dingtalk_yida_form_instances_query_url(),
                "https://api.dingtalk.com/v1.0/yida/forms/instances/ids/query",
            )
        finally:
            restore_env("DINGTALK_YIDA_FORM_INSTANCES_QUERY_URL", old_query_url)
            restore_env("DINGTALK_WORKFLOW_API_BASE", old_base_url)

    def test_dingtalk_token_cache_is_scoped_by_app(self):
        captured = []
        old_client_id = os.environ.get("DINGTALK_CLIENT_ID")
        old_client_secret = os.environ.get("DINGTALK_CLIENT_SECRET")
        old_enabled = os.environ.get("DINGTALK_ORGAPP_TOKEN_ENABLED")
        try:
            os.environ["DINGTALK_CLIENT_SECRET"] = "shared-secret"
            os.environ["DINGTALK_ORGAPP_TOKEN_ENABLED"] = "true"

            def fake_http_get(url, params=None, **kwargs):
                captured.append(params["appkey"])
                return FakeResponse(200, {
                    "errcode": 0,
                    "access_token": "token-for-" + params["appkey"],
                    "expires_in": 7200,
                })

            self.mod.http_get = fake_http_get
            os.environ["DINGTALK_CLIENT_ID"] = "app-a"
            self.assertEqual(self.mod.get_dingtalk_access_token(), "token-for-app-a")
            os.environ["DINGTALK_CLIENT_ID"] = "app-b"
            self.assertEqual(self.mod.get_dingtalk_access_token(), "token-for-app-b")
            os.environ["DINGTALK_CLIENT_ID"] = "app-a"
            self.assertEqual(self.mod.get_dingtalk_access_token(), "token-for-app-a")
            self.assertEqual(captured, ["app-a", "app-b"])
        finally:
            restore_env("DINGTALK_CLIENT_ID", old_client_id)
            restore_env("DINGTALK_CLIENT_SECRET", old_client_secret)
            restore_env("DINGTALK_ORGAPP_TOKEN_ENABLED", old_enabled)

    def test_dingtalk_token_does_not_fallback_when_orgapp_gettoken_fails(self):
        old_client_id = os.environ.get("DINGTALK_CLIENT_ID")
        old_client_secret = os.environ.get("DINGTALK_CLIENT_SECRET")
        old_enabled = os.environ.get("DINGTALK_ORGAPP_TOKEN_ENABLED")
        old_fallback = os.environ.get("DINGTALK_ORGAPP_TOKEN_FALLBACK_ENABLED")
        try:
            os.environ["DINGTALK_CLIENT_ID"] = "app-key-001"
            os.environ["DINGTALK_CLIENT_SECRET"] = "app-secret-001"
            os.environ["DINGTALK_ORGAPP_TOKEN_ENABLED"] = "true"
            os.environ["DINGTALK_ORGAPP_TOKEN_FALLBACK_ENABLED"] = "false"

            self.mod.http_get = lambda *args, **kwargs: FakeResponse(200, {"errcode": 88, "errmsg": "invalid appkey"}, text='{"errcode":88,"errmsg":"invalid appkey"}')
            self.mod.http_post = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("oauth fallback must not be called"))

            with self.assertRaises(self.mod.ReviewError):
                self.mod.get_dingtalk_access_token()
            self.assertEqual(self.mod.dingtalk_token_debug_info()["source"], "orgapp_gettoken_failed")
        finally:
            restore_env("DINGTALK_CLIENT_ID", old_client_id)
            restore_env("DINGTALK_CLIENT_SECRET", old_client_secret)
            restore_env("DINGTALK_ORGAPP_TOKEN_ENABLED", old_enabled)
            restore_env("DINGTALK_ORGAPP_TOKEN_FALLBACK_ENABLED", old_fallback)


if __name__ == "__main__":
    unittest.main()
