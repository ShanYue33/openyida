import html
import hashlib
import json
import os
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, quote, urlencode, urlparse


DEAP_AI_ENDPOINT = "https://api-deap.dingtalk.com/v1/assistant/responses"
DEAP_AI_TIMEOUT_SECONDS = 120
DEAP_AI_RETRY_ATTEMPTS = 3
DEAP_AI_MAX_INPUT_CHARS = 9000
DEAP_AI_HARD_MAX_INPUT_CHARS = 9000
DEAP_AI_MAX_DOCUMENT_CHARS = 50000
DEAP_AI_MAX_CHUNKS = 8
DEAP_AI_CHUNK_OVERLAP_CHARS = 600
DEAP_AI_GLOBAL_FACTS_MAX_CHARS = 1500
DEAP_AI_DOCUMENT_OUTLINE_MAX_CHARS = 600
DEAP_AI_PARSE_RETRY_RESERVE_CHARS = 800
DEAP_AI_PARSE_ATTEMPTS = 2
DINGTALK_NOTIFY_TIMEOUT_SECONDS = 15
AI_BODY_TEXT_MAX_CHARS = 5200
AI_FORMAT_SOURCE_MAX_CHARS = 1800
AI_SUMMARY_MAX_CHARS = 800
AI_RAW_RESPONSE_PREVIEW_CHARS = 1200
FLOW_DIAGNOSTICS_MAX_CHARS = 12000
FLOW_DIAGNOSTICS_FIELD_ENV = "YIDA_FLOW_DIAGNOSTICS_FIELD_ID"
REQUEST_FLOW_DIAGNOSTICS_FIELD_ENV = "YIDA_REQUEST_FLOW_DIAGNOSTICS_FIELD_ID"
NOTICE_FLOW_DIAGNOSTICS_FIELD_ENV = "YIDA_NOTICE_FLOW_DIAGNOSTICS_FIELD_ID"
REPORT_FLOW_DIAGNOSTICS_FIELD_ENV = "YIDA_REPORT_FLOW_DIAGNOSTICS_FIELD_ID"
BRIEFING_FLOW_DIAGNOSTICS_FIELD_ENV = "YIDA_BRIEFING_FLOW_DIAGNOSTICS_FIELD_ID"
MEETING_MINUTES_FLOW_DIAGNOSTICS_FIELD_ENV = "YIDA_MEETING_MINUTES_FLOW_DIAGNOSTICS_FIELD_ID"
AI_RISK_DETAIL_COUNT_FIELD_ENV = "YIDA_AI_RISK_DETAIL_COUNT_FIELD_ID"
REQUEST_AI_RISK_DETAIL_COUNT_FIELD_ENV = "YIDA_REQUEST_AI_RISK_DETAIL_COUNT_FIELD_ID"
NOTICE_AI_RISK_DETAIL_COUNT_FIELD_ENV = "YIDA_NOTICE_AI_RISK_DETAIL_COUNT_FIELD_ID"
RISK_LEVEL_FORMAT_ENV = "YIDA_RISK_LEVEL_FORMAT"
RISK_LEVEL_EMOJI_ENABLED_ENV = "YIDA_RISK_LEVEL_EMOJI_ENABLED"
RISK_STATS_FIELD_ENV = "YIDA_RISK_STATS_FIELD_ID"
REQUEST_RISK_STATS_FIELD_ENV = "YIDA_REQUEST_RISK_STATS_FIELD_ID"
NOTICE_RISK_STATS_FIELD_ENV = "YIDA_NOTICE_RISK_STATS_FIELD_ID"
DECISION_ITEM_AI_ENABLED_ENV = "DECISION_ITEM_AI_ENABLED"
DEAP_DECISION_AI_ASSISTANT_ID_ENV = "DEAP_DECISION_AI_ASSISTANT_ID"
DEAP_DECISION_AI_ASSISTANT_ID_DEFAULT = "64c5fe31-adef-4585-a333-71fcfd033db7"
HARD_RULES_ENABLED_ENV = "YIDA_HARD_RULES_ENABLED"
HARD_RULES_SHADOW_MODE_ENV = "YIDA_HARD_RULES_SHADOW_MODE"
HARD_RULE_F2_ENABLED_ENV = "YIDA_HARD_RULE_F2_ENABLED"
HARD_RULE_F5_ENABLED_ENV = "YIDA_HARD_RULE_F5_ENABLED"
HARD_RULE_K6_ENABLED_ENV = "YIDA_HARD_RULE_K6_ENABLED"
RULE_CATALOG_ENFORCEMENT_ENV = "YIDA_RULE_CATALOG_ENFORCEMENT"
YIDA_DECISION_ITEMS_FIELD_ENV = "YIDA_DECISION_ITEMS_FIELD_ID"
YIDA_REQUEST_DECISION_ITEMS_FIELD_ENV = "YIDA_REQUEST_DECISION_ITEMS_FIELD_ID"
YIDA_NOTICE_DECISION_ITEMS_FIELD_ENV = "YIDA_NOTICE_DECISION_ITEMS_FIELD_ID"
YIDA_DECISION_LEVEL_FIELD_ENV = "YIDA_DECISION_LEVEL_FIELD_ID"
YIDA_REQUEST_DECISION_LEVEL_FIELD_ENV = "YIDA_REQUEST_DECISION_LEVEL_FIELD_ID"
YIDA_NOTICE_DECISION_LEVEL_FIELD_ENV = "YIDA_NOTICE_DECISION_LEVEL_FIELD_ID"
REVIEW_RECORD_DECISION_ITEMS_FIELD_ENV = "REVIEW_RECORD_DECISION_ITEMS_FIELD_ID"
REVIEW_RECORD_DECISION_CONFIDENCE_FIELD_ENV = "REVIEW_RECORD_DECISION_CONFIDENCE_FIELD_ID"
REVIEW_RECORD_DECISION_BASIS_FIELD_ENV = "REVIEW_RECORD_DECISION_BASIS_FIELD_ID"
REVIEW_RECORD_DECISION_NEED_MANUAL_FIELD_ENV = "REVIEW_RECORD_DECISION_NEED_MANUAL_FIELD_ID"
REVIEW_RECORD_DECISION_SUMMARY_FIELD_ENV = "REVIEW_RECORD_DECISION_SUMMARY_FIELD_ID"
REVIEW_RECORD_DECISION_LEVEL_FIELD_ENV = "REVIEW_RECORD_DECISION_LEVEL_FIELD_ID"
HTTP_TIMEOUT_SECONDS = 30
BACKGROUND_SMOKE_SLEEP_SECONDS = 60
TRIAL_REVIEW_LEASE_MS = 15 * 60 * 1000
APP_TYPE_DEFAULT = "APP_HL6JOAPZ663QR164WQNM"
REVIEW_RECORD_FORM_UUID = "FORM-084396385E9D4F4EB798DBE38AA0C4663AOB"
REQUEST_FORM_UUID = "FORM-579A4A3E99314C77847A8924A5DEAFD4YHCX"
NOTICE_FORM_UUID = "FORM-B8F2FC03910F4B6DA40E7ED186372968Q97J"
REPORT_FORM_UUID = "FORM-F974D5AE2CCE4217AF02C11E7AD18904729W"
BRIEFING_FORM_UUID = "FORM-B99AC75BF93D4515AFCB677B006E586DOHMO"
MEETING_MINUTES_FORM_UUID = "FORM-215C85F578224CEB878B1AEF1DA24B899E0H"
DECISION_ITEM_SOURCE_FIELD_DEFAULT = "selectField_m5upboso"
FORM_UUID_DOCUMENT_TYPES = {
    REQUEST_FORM_UUID: "请示",
    NOTICE_FORM_UUID: "通知",
    REPORT_FORM_UUID: "报告",
    BRIEFING_FORM_UUID: "通报",
    MEETING_MINUTES_FORM_UUID: "会议纪要",
}
DOCUMENT_TYPE_FORM_UUIDS = {
    "请示": REQUEST_FORM_UUID,
    "request": REQUEST_FORM_UUID,
    "璇风ず": REQUEST_FORM_UUID,
    "通知": NOTICE_FORM_UUID,
    "notice": NOTICE_FORM_UUID,
    "閫氱煡": NOTICE_FORM_UUID,
    "报告": REPORT_FORM_UUID,
    "report": REPORT_FORM_UUID,
    "通报": BRIEFING_FORM_UUID,
    "briefing": BRIEFING_FORM_UUID,
    "会议纪要": MEETING_MINUTES_FORM_UUID,
    "meetingMinutes": MEETING_MINUTES_FORM_UUID,
    "meeting_minutes": MEETING_MINUTES_FORM_UUID,
}
SUPPORTED_SOURCE_FORM_UUIDS = (
    REQUEST_FORM_UUID,
    NOTICE_FORM_UUID,
    REPORT_FORM_UUID,
    BRIEFING_FORM_UUID,
    MEETING_MINUTES_FORM_UUID,
)
DECISION_ITEM_OPTIONS = (
    "党的建设",
    "法人治理",
    "战略与规划",
    "投资与资产管理",
    "财务与资金",
    "人力资源与薪酬",
    "数智化转型",
    "市场与销售",
    "供应链与交付",
    "安全与环保",
    "合规与风控",
    "综合行政与后勤",
)
DECISION_LEVEL_OPTIONS = ("核心决策", "日常事务")
CODE_VERSION = "official-document-ai-review-2026-07-30-v95-long-document-chunking"
AI_REVIEW_SCHEMA_VERSION = "1.0"
NO_RISK_SUMMARY = "未发现符合当前企业知识规则触发条件的风险问题。"
FILTERED_RISK_SUMMARY = "AI返回的风险明细格式不完整，异常内容已过滤，请人工审核。"
UUID_PATTERN = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
DETAIL_BUSINESS_KEYS = (
    "riskLevel",
    "title",
    "issueTitle",
    "rule",
    "position",
    "location",
    "description",
    "suggestion",
    "snippet",
    "originalSnippet",
    "action",
    "handleType",
)
DETAIL_BUSINESS_FIELD_KEYS = (
    "detailRiskLevel",
    "detailIssueTitle",
    "detailRule",
    "detailLocation",
    "detailDescription",
    "detailSuggestion",
    "detailOriginalSnippet",
    "detailHandleType",
)
CANONICAL_RISK_LEVELS = ("红色风险", "黄色预警", "蓝色提示")
HARD_RULE_DEFINITIONS = {
    "F2_BODY_MISSING": {
        "rule": "F2 要素完整性",
        "riskLevel": "红色风险",
        "handleType": "修改后再提交",
    },
    "F2_DUPLICATE_TITLE": {
        "rule": "F2 要素完整性",
        "riskLevel": "红色风险",
        "handleType": "修改后再提交",
    },
    "F2_MANUAL_SIGNATURE": {
        "rule": "F2 要素完整性",
        "riskLevel": "红色风险",
        "handleType": "修改后再提交",
    },
    "F5_REQUEST_CLOSING": {
        "rule": "F5 文种专属结束语规范",
        "riskLevel": "红色风险",
        "handleType": "修改后再提交",
    },
    "K6_SYSTEM_TERM_MISMATCH": {
        "rule": "K6 企业术语及缩略语规范",
        "riskLevel": "红色风险",
        "handleType": "修改后再提交",
    },
}
REQUEST_STANDARD_CLOSINGS = ("妥否，请批示。",)
KNOWN_RULE_IDS = {
    "P1", "P2", "P3",
    "B1", "B2",
    "F1", "F2", "F3", "F4", "F5",
    "K1", "K2", "K4", "K5", "K6",
}
RISK_LEVEL_EMOJI_LABELS = {
    "红色风险": "🔴 红色风险",
    "黄色预警": "⚠️ 黄色预警",
    "蓝色提示": "ℹ️ 蓝色提示",
}
RISK_LEVEL_BRACKET_LABELS = {
    "红色风险": "【红色风险】",
    "黄色预警": "【黄色预警】",
    "蓝色提示": "【蓝色提示】",
}
DINGTALK_YIDA_FORM_BATCH_SAVE_URL = "https://api.dingtalk.com/v1.0/yida/forms/instances/batchSave"
DINGTALK_YIDA_FORM_INSTANCE_COMPONENTS_UPDATE_URL = "https://api.dingtalk.com/v1.0/yida/forms/instances/components"
DINGTALK_YIDA_FORM_INSTANCE_UPDATE_URL = "https://api.dingtalk.com/v2.0/yida/forms/instances"
DINGTALK_YIDA_FORM_SUBTABLE_UPDATE_URL = "https://api.dingtalk.com/v2.0/yida/forms/updateSubTable"
DINGTALK_YIDA_FORM_SUBTABLE_UPDATE_BY_ROW_ID_URL = "https://api.dingtalk.com/v2.0/yida/forms/updateSubTableByRowId"
DINGTALK_YIDA_TASK_EXECUTE_URL = "https://api.dingtalk.com/v1.0/yida/tasks/execute"
DINGTALK_YIDA_PROCESS_INSTANCE_IDS_URL = "https://api.dingtalk.com/v1.0/yida/processes/instanceIds"

SESSION = None
IN_FLIGHT_REQUEST_IDS = set()
DINGTALK_ACCESS_TOKEN_CACHE: Dict[Tuple[str, str], Dict[str, Any]] = {}
DINGTALK_ACCESS_TOKEN_CACHE_LOCK = threading.Lock()
DINGTALK_ACCESS_TOKEN_LAST_INFO: Dict[str, Any] = {}


REVIEW_RECORD_FIELDS = {
    "sourceType": "selectField_dfub2vsjy",
    "sourceForm": "textField_dfub3a3qx",
    "sourceFormUuid": "textField_dfub4ghim",
    "sourceInstanceId": "textField_dfub5lk8y",
    "triggerType": "selectField_dfub6wm6r",
    "companyName": "textField_dfub7zvrl",
    "documentType": "selectField_dfub8a2s1",
    "documentTitle": "textField_dfub9uw8u",
    "summary": "textareaField_dfubadj6b",
    "documentNo": "textField_dfubbyffz",
    "reviewStatus": "selectField_dfubcrgfa",
    "reviewConclusion": "selectField_dfubdx2ij",
    "riskSummary": "textareaField_dfubexqzc",
    "redCount": "numberField_dfubfioi7",
    "yellowCount": "numberField_dfubgv03k",
    "blueCount": "numberField_dfubh3q4o",
    "reviewTime": "dateField_dfubi595u",
    "reviewer": "employeeField_dfubj9nbp",
    "initiatorDepartment": "textField_w1or1e5p7",
    "reviewCount": "numberField_dfubkbloj",
    "isFormalProcess": "selectField_dfubllalc",
    "detailTable": "tableField_dfubmf7ss",
    "detailIssueTitle": "textField_dfubnixid",
    "detailRiskLevel": "selectField_dfubo86lm",
    "detailRule": "textareaField_dfubpache",
    "detailLocation": "textField_dfubqf5ok",
    "detailDescription": "textareaField_dfubrb36n",
    "detailSuggestion": "textareaField_dfubsn87o",
    "detailHandleType": "selectField_dfubtlxmk",
    "decisionItems": "multiSelectField_1sd11gcba",
    "decisionConfidence": "textareaField_1sd32szjr",
    "decisionBasis": "textareaField_1sd33u783",
    "decisionNeedManual": "selectField_1sd34qxwt",
    "decisionSummary": "textareaField_1sd353pjy",
    "decisionLevel": "selectField_18v51oabl",
}


FORM_FIELD_MAPS = {
    REQUEST_FORM_UUID: {
        "sourceForm": "请示-新网科技",
        "decisionItems": DECISION_ITEM_SOURCE_FIELD_DEFAULT,
        "decisionLevel": "selectField_us3a1yh9h",
        "status": "selectField_e0aj1ilc6",
        "conclusion": "selectField_e0aj2lrp1",
        "riskSummary": "textareaField_e0aj3zori",
        "redCount": "numberField_e0aj4y7ew",
        "yellowCount": "numberField_e0aj5p1xj",
        "blueCount": "numberField_e0aj6exm7",
        "reviewTime": "dateField_e0aj78q69",
        "recordId": "textField_e0aj8afe9",
        "reviewCount": "numberField_e0aj9zpcl",
        "returnModifyCount": "numberField_e0aja6m88",
        "detailTable": "tableField_e0akbqx0l",
        "detailIssueTitle": "textField_e0akcxv7q",
        "detailRiskLevel": "selectField_e0akd1s6d",
        "detailRule": "textareaField_e0ake9jdo",
        "detailLocation": "textField_e0akfnvh8",
        "detailOriginalSnippet": "textareaField_e0akg8hi8",
        "detailDescription": "textareaField_e0akh3sz6",
        "detailSuggestion": "textareaField_e0akikchy",
        "detailHandleType": "selectField_e0akj0y60",
        "flowDiagnostics": "textareaField_mpzcscry",
    },
    NOTICE_FORM_UUID: {
        "sourceForm": "通知-新网科技",
        "decisionItems": DECISION_ITEM_SOURCE_FIELD_DEFAULT,
        "decisionLevel": "selectField_0is8159ks",
        "status": "selectField_dzf61v4jk",
        "conclusion": "selectField_dzf72nxrg",
        "riskSummary": "textareaField_dzf73nm2u",
        "redCount": "numberField_dzf744hdi",
        "yellowCount": "numberField_dzf75daa5",
        "blueCount": "numberField_dzf76hhff",
        "reviewTime": "dateField_dzf77dshk",
        "recordId": "textField_dzf78sf20",
        "reviewCount": "numberField_dzf79rdxz",
        "returnModifyCount": "numberField_dzf7acnyo",
        "detailTable": "tableField_dzf7biwn6",
        "detailIssueTitle": "textField_dzf7cykht",
        "detailRiskLevel": "selectField_dzf7dlk4s",
        "detailRule": "textareaField_dzf7exrns",
        "detailLocation": "textField_dzf7fddmd",
        "detailOriginalSnippet": "textareaField_dzf7gh2iz",
        "detailDescription": "textareaField_dzf7hsrni",
        "detailSuggestion": "textareaField_dzf7iiyyd",
        "detailHandleType": "selectField_dzf7j7s4y",
    },
    REPORT_FORM_UUID: {
        "sourceForm": "报告-新网科技",
        "decisionItems": DECISION_ITEM_SOURCE_FIELD_DEFAULT,
        "decisionLevel": "selectField_in2l12vnv",
        "status": "selectField_in2n22gex",
        "conclusion": "selectField_in2n3yctp",
        "riskSummary": "textareaField_in2n4xn0z",
        "redCount": "numberField_in2n5ad1n",
        "yellowCount": "numberField_in2n6txa1",
        "blueCount": "numberField_in2o7is7r",
        "reviewTime": "dateField_in2o8kha0",
        "recordId": "textField_in2o93ayg",
        "reviewCount": "numberField_in2oayfcy",
        "returnModifyCount": "numberField_in2obbn0d",
        "detailTable": "tableField_in2ocqn9j",
        "detailIssueTitle": "textField_in2odc87c",
        "detailRiskLevel": "selectField_in2oebc0o",
        "detailRule": "textareaField_in2of4sts",
        "detailLocation": "textField_in2ogtlto",
        "detailOriginalSnippet": "textareaField_in2oh21i4",
        "detailDescription": "textareaField_in2oip8kc",
        "detailSuggestion": "textareaField_in2ojtw7b",
        "detailHandleType": "selectField_in2okllf1",
    },
    BRIEFING_FORM_UUID: {
        "sourceForm": "通报-新网科技",
        "decisionItems": DECISION_ITEM_SOURCE_FIELD_DEFAULT,
        "decisionLevel": "selectField_j32311289",
        "status": "selectField_j3232z1kd",
        "conclusion": "selectField_j3233xs4r",
        "riskSummary": "textareaField_j3234hk30",
        "redCount": "numberField_j3235i18j",
        "yellowCount": "numberField_j3246s797",
        "blueCount": "numberField_j3247th6j",
        "reviewTime": "dateField_j3248csj5",
        "recordId": "textField_j3249pf1y",
        "reviewCount": "numberField_j324ahw4g",
        "returnModifyCount": "numberField_j324bwrgy",
        "detailTable": "tableField_j324cb81n",
        "detailIssueTitle": "textField_j324dsizr",
        "detailRiskLevel": "selectField_j324ejsbv",
        "detailRule": "textareaField_j324fbh5e",
        "detailLocation": "textField_j324g7ble",
        "detailOriginalSnippet": "textareaField_j324hs7qu",
        "detailDescription": "textareaField_j324iwv8t",
        "detailSuggestion": "textareaField_j324jpifh",
        "detailHandleType": "selectField_j324khdvm",
    },
    MEETING_MINUTES_FORM_UUID: {
        "sourceForm": "会议纪要-新网科技",
        "decisionItems": DECISION_ITEM_SOURCE_FIELD_DEFAULT,
        "decisionLevel": "selectField_kh161xnlg",
        "status": "selectField_kh1623k25",
        "conclusion": "selectField_kh163w8p8",
        "riskSummary": "textareaField_kh164g2m2",
        "redCount": "numberField_kh175n88l",
        "yellowCount": "numberField_kh176ckg3",
        "blueCount": "numberField_kh177jarc",
        "reviewTime": "dateField_kh178dyg1",
        "recordId": "textField_kh1799e0u",
        "reviewCount": "numberField_kh17ai1tv",
        "returnModifyCount": "numberField_kh17b4pgh",
        "detailTable": "tableField_kh17cnlxe",
        "detailIssueTitle": "textField_kh17d31g2",
        "detailRiskLevel": "selectField_kh17eo1k1",
        "detailRule": "textareaField_kh17f26wr",
        "detailLocation": "textField_kh17gg1jx",
        "detailOriginalSnippet": "textareaField_kh17h74ph",
        "detailDescription": "textareaField_kh17iotpw",
        "detailSuggestion": "textareaField_kh17j7qi9",
        "detailHandleType": "selectField_kh17km1kp",
    },
}


FORM_SOURCE_FIELDS = {
    REQUEST_FORM_UUID: {
        "documentTitle": "textField_m5f4ft0m",
        "summary": "textareaField_m5upbosi",
        "bodyRichText": "editorField_m553lkky",
        "attachments": "attachmentField_m5m5urx9",
        "documentNo": "serialNumberField_m1kh7u5h",
        "drafter": "employeeField_m1od3yib",
        "drafterDepartment": "departmentSelectField_m1od3yic",
        "reviewer": "employeeField_m7oetnqt",
        "countersigner": "employeeField_m7oetnqu",
        "approver": "employeeField_m7oetnqv",
        "reviewCount": "numberField_e0aj9zpcl",
        "returnModifyCount": "numberField_e0aja6m88",
    },
    NOTICE_FORM_UUID: {
        "documentTitle": "textField_m5f4ft0m",
        "summary": "textareaField_m5upbosi",
        "bodyRichText": "editorField_m553lkky",
        "attachments": "attachmentField_m5m5urx9",
        "documentNo": "serialNumberField_m1kh7u5h",
        "drafter": "employeeField_m1od3yib",
        "drafterDepartment": "departmentSelectField_m1od3yic",
        "reviewer": "employeeField_m7twjn9s",
        "countersigner": "employeeField_m7twjn9t",
        "approver": "employeeField_m7twjn9u",
        "reviewCount": "numberField_dzf79rdxz",
        "returnModifyCount": "numberField_dzf7acnyo",
    },
    REPORT_FORM_UUID: {
        "documentTitle": "textField_m5f4ft0m",
        "summary": "textareaField_m5upbosi",
        "bodyRichText": "editorField_m553lkky",
        "attachments": "attachmentField_m5m5urx9",
        "documentNo": "serialNumberField_m1kh7u5h",
        "drafter": "employeeField_m1od3yib",
        "drafterDepartment": "departmentSelectField_m1od3yic",
        "reviewer": "employeeField_m7suvqnl",
        "countersigner": "employeeField_m7suvqnm",
        "approver": "employeeField_m7suvqnn",
        "reviewCount": "numberField_in2oayfcy",
        "returnModifyCount": "numberField_in2obbn0d",
    },
    BRIEFING_FORM_UUID: {
        "documentTitle": "textField_m5f4ft0m",
        "summary": "textareaField_m5upbosi",
        "bodyRichText": "editorField_md2gin32",
        "attachments": "attachmentField_m5m5urx9",
        "documentNo": "serialNumberField_m1kh7u5h",
        "drafter": "employeeField_m1od3yib",
        "drafterDepartment": "departmentSelectField_m1od3yic",
        "reviewer": "employeeField_m7trw6ao",
        "countersigner": "employeeField_m7trw6ap",
        "approver": "employeeField_m7trw6aq",
        "reviewCount": "numberField_j324ahw4g",
        "returnModifyCount": "numberField_j324bwrgy",
    },
    MEETING_MINUTES_FORM_UUID: {
        "documentTitle": "textField_m5f4ft0m",
        "summary": "textareaField_m5upbosi",
        "bodyRichText": "editorField_m553lkky",
        "attachments": "attachmentField_m5m5urx9",
        "documentNo": "serialNumberField_m1kh7u5h",
        "drafter": "employeeField_m1od3yib",
        "drafterDepartment": "departmentSelectField_m1od3yic",
        "reviewer": "employeeField_m7ttv19s",
        "countersigner": "employeeField_m7ttv19t",
        "approver": "employeeField_m7ttv19u",
        "reviewCount": "numberField_kh17ai1tv",
        "returnModifyCount": "numberField_kh17b4pgh",
    },
}


class ReviewError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class SilentContext:
    def log(self, message: str) -> None:
        return None

    def error(self, message: str) -> None:
        return None


def main(context):
    payload: Dict[str, Any] = {}
    request_id = "unknown"
    try:
        payload = parse_request_payload(context)
        request_id = ensure_request_id(payload)
        payload["reviewSessionId"] = ensure_review_session_id(payload, request_id)
        mode = str(payload.get("mode") or "trial").strip().lower()
        payload["mode"] = mode
        log_status(context, request_id, "started", mode)

        if mode == "health":
            return context.res.json({
                "success": True,
                "status": "completed",
                "requestId": request_id,
                "codeVersion": CODE_VERSION,
                "message": "official_document_ai_review is running",
            })

        if mode == "background_smoke":
            return accept_background_smoke(context, payload, request_id)

        if mode == "write_smoke":
            return run_write_smoke(context, payload, request_id)

        if mode == "ai_smoke":
            return run_ai_smoke(context, payload, request_id)

        if mode == "return_smoke":
            return run_return_smoke(context, payload, request_id)

        if mode == "subtable_clear_smoke":
            return run_subtable_clear_smoke(context, payload, request_id)

        if mode == "subtable_delete_rule_smoke":
            return run_subtable_delete_rule_smoke(context, payload, request_id)

        if mode == "yida_auth_smoke":
            return run_yida_auth_smoke(context, payload, request_id)

        if mode == "dingtalk_token_smoke":
            return run_dingtalk_token_smoke(context, payload, request_id)

        if mode == "dingtalk_records_smoke":
            return run_dingtalk_records_smoke(context, payload, request_id)

        if mode == "formal":
            log_status(context, request_id, "running", "formal_payload_received", build_received_identity_log(payload))
            hydrate_formal_payload(payload)

        validate_payload(payload)
        if mode == "formal":
            log_status(context, request_id, "running", "idempotency_check_start", idempotency_log_detail(payload))
        idempotent = build_idempotent_result_if_done(payload)
        if idempotent:
            log_status(context, request_id, "completed", "idempotent", {
                "recordId": idempotent.get("recordId"),
                "forceReview": False,
            })
            return context.res.json(idempotent)

        review_count, return_modify_count = get_review_counters(payload)
        trial_receipt: Optional[Dict[str, Any]] = None
        if mode == "trial":
            trial_receipt = prepare_trial_review_receipt(payload, review_count)
            if not trial_receipt.get("startReview"):
                log_status(context, request_id, "completed", "trial_receipt_idempotent", {
                    "recordId": trial_receipt.get("recordId") or "",
                    "status": (trial_receipt.get("response") or {}).get("status") or "",
                })
                return context.res.json(trial_receipt["response"])
        run_mode = resolve_run_mode(payload)

        if run_mode not in ("sync", "synchronous"):
            if mode == "formal":
                log_status(context, request_id, "running", "formal_reset_start")
                processing_warning = safe_mark_formal_processing(payload, review_count)
                log_status(context, request_id, "running", "formal_reset_prepare", payload.get("_formalResetPrepareDetail") or build_formal_reset_prepare_detail(payload, review_count))
                if payload.get("_formalResetApiDone"):
                    log_status(context, request_id, "running", "formal_reset_api_done", payload.get("_formalResetApiDetail"))
                if processing_warning:
                    payload.setdefault("_warnings", []).append(processing_warning)
                    log_status(context, request_id, "failed", formal_reset_failure_log_code(payload), build_formal_reset_failure_log_detail(payload, processing_warning))
                    return context.res.json(build_reset_failed_result(request_id, payload, processing_warning))
                else:
                    log_status(context, request_id, "running", "formal_reset_done", payload.get("_formalResetVerifyDetail"))
            start_background_review(payload, review_count, return_modify_count)
            if mode == "formal":
                log_status(context, request_id, "running", "background_review_started")
            log_status(context, request_id, "accepted", "background")
            accepted = build_accepted_result(
                request_id,
                "AI review reset accepted; CHFAAS will continue in background",
                str((trial_receipt or {}).get("recordId") or ""),
            )
            if payload.get("_warnings"):
                accepted["warnings"] = list(payload.get("_warnings") or [])
            return context.res.json(accepted)

        if mode == "formal":
            log_status(context, request_id, "running", "formal_reset_start")
            processing_warning = safe_mark_formal_processing(payload, review_count)
            log_status(context, request_id, "running", "formal_reset_prepare", payload.get("_formalResetPrepareDetail") or build_formal_reset_prepare_detail(payload, review_count))
            if payload.get("_formalResetApiDone"):
                log_status(context, request_id, "running", "formal_reset_api_done", payload.get("_formalResetApiDetail"))
            if processing_warning:
                payload.setdefault("_warnings", []).append(processing_warning)
                log_status(context, request_id, "failed", formal_reset_failure_log_code(payload), build_formal_reset_failure_log_detail(payload, processing_warning))
                return context.res.json(build_reset_failed_result(request_id, payload, processing_warning))
            else:
                log_status(context, request_id, "running", "formal_reset_done", payload.get("_formalResetVerifyDetail"))

        parsed = run_ai_review_pipeline(
            payload,
            request_id=request_id if mode == "formal" else "",
        )
        apply_deterministic_reviews(payload, parsed)
        if mode == "formal":
            log_status(context, request_id, "running", "ai_parse_done", review_detail_count_log_detail(parsed, payload))
            log_status(context, request_id, "running", "persist_success_start")

        result = persist_success(payload, parsed, review_count, return_modify_count)
        result_log_status, result_log_code = review_result_log_status_and_code(result, payload)
        log_status(context, request_id, result_log_status, result_log_code, review_detail_count_log_detail(parsed, payload))
        log_success_diagnostics(context, request_id, result, payload)
        return context.res.json(result)
    except Exception as err:
        result = handle_failure(context, payload, request_id, err)
        return context.res.json(result)


def build_accepted_result(request_id: str, message: str, record_id: str = "") -> Dict[str, Any]:
    result = {
        "success": True,
        "status": "accepted",
        "requestId": request_id,
        "message": message,
        "backgroundMode": True,
    }
    if record_id:
        result["recordId"] = record_id
    return result


def build_reset_failed_result(request_id: str, payload: Dict[str, Any], warning: str) -> Dict[str, Any]:
    error_code = str(payload.get("_formalResetFailureCode") or "FORMAL_RESET_FAILED")
    error_message = "AI review reset failed before background review; background job was not started"
    if error_code == "FORMAL_RESET_VERIFY_FAILED":
        error_message = "AI review reset API returned success but source form values were not updated; background job was not started"
    result = {
        "success": False,
        "status": "failed",
        "requestId": request_id,
        "codeVersion": CODE_VERSION,
        "errorCode": error_code,
        "errorMessage": error_message,
        "warnings": list(payload.get("_warnings") or [warning]),
        "backgroundMode": False,
    }
    diagnostics = payload.get("_formalResetVerifyDetail") or payload.get("_formalResetApiDetail") or payload.get("_formalResetPrepareDetail")
    if isinstance(diagnostics, dict):
        result["resetDiagnostics"] = safe_log_detail(diagnostics)
    return result


def formal_reset_failure_log_code(payload: Dict[str, Any]) -> str:
    if str(payload.get("_formalResetFailureCode") or "") == "FORMAL_RESET_VERIFY_FAILED":
        return "formal_reset_verify_failed"
    return "formal_reset_failed"


def build_formal_reset_failure_log_detail(payload: Dict[str, Any], warning: str) -> Dict[str, Any]:
    detail: Dict[str, Any] = {
        "warning": warning,
        "errorCode": str(payload.get("_formalResetFailureCode") or "FORMAL_RESET_FAILED"),
    }
    diagnostics = payload.get("_formalResetVerifyDetail") or payload.get("_formalResetApiDetail") or payload.get("_formalResetPrepareDetail")
    if isinstance(diagnostics, dict):
        detail.update(diagnostics)
    return detail


def resolve_run_mode(payload: Dict[str, Any]) -> str:
    explicit_run_mode = str(payload.get("runMode") or payload.get("executionMode") or "").strip().lower()
    if is_formal_process_connector_trigger(payload):
        if explicit_run_mode in ("sync", "synchronous"):
            payload.setdefault("_warnings", []).append(
                "runMode=sync ignored for yida_process_connector because Appwrite synchronous execution is limited to 30 seconds"
            )
        return "background"
    if explicit_run_mode:
        return explicit_run_mode
    if should_wait_for_formal_review(payload):
        return "sync"
    return "background"


def should_wait_for_formal_review(payload: Dict[str, Any]) -> bool:
    if payload.get("mode") != "formal":
        return False
    if truthy(payload.get("waitForReview")) or truthy(payload.get("waitForResult")):
        return True
    return False


def accept_background_smoke(context, payload: Dict[str, Any], request_id: str):
    sleep_seconds = to_int(payload.get("sleepSeconds"))
    if sleep_seconds <= 0:
        sleep_seconds = BACKGROUND_SMOKE_SLEEP_SECONDS
    start_detached_thread(background_smoke_job, clone_payload(payload), request_id, sleep_seconds)
    log_status(context, request_id, "accepted", "background_smoke")
    return context.res.json(build_accepted_result(
        request_id,
        "background smoke accepted; verify callback or test record after sleep",
    ))


def run_write_smoke(context, payload: Dict[str, Any], request_id: str):
    smoke_payload = build_smoke_record_payload(payload, request_id)
    parsed = build_smoke_record_result()
    record_id = create_review_record(smoke_payload, parsed, current_time_ms(), "审查完成", 1)
    log_status(context, request_id, "completed", "write_smoke")
    return context.res.json({
        "success": True,
        "status": "completed",
        "requestId": request_id,
        "recordId": record_id,
        "message": "write smoke completed",
    })


def run_ai_smoke(context, payload: Dict[str, Any], request_id: str):
    input_text = str(payload.get("input") or "请只回复 OK。").strip()
    if not input_text:
        input_text = "请只回复 OK。"
    ai_text = call_dingtalk_ai(input_text, payload=payload)
    log_status(context, request_id, "completed", "ai_smoke")
    return context.res.json({
        "success": True,
        "status": "completed",
        "requestId": request_id,
        "message": "DEAP AI smoke completed",
        "aiTextPreview": ai_text[:300],
        "aiTextLength": len(ai_text),
    })


def run_return_smoke(context, payload: Dict[str, Any], request_id: str):
    payload["requestId"] = request_id
    warning = complete_flow_task(payload, "return_to_drafter", str(payload.get("remark") or "AI审查未通过，退回发起人修改"))
    success = not bool(warning) or warning.startswith("restartInstance completed; verification incomplete")
    log_status(context, request_id, "completed" if success else "failed", "return_smoke")
    response = {
        "success": success,
        "status": "completed" if success else "failed",
        "requestId": request_id,
        "codeVersion": CODE_VERSION,
        "routeDecision": "return_to_drafter",
        "warning": warning,
        "message": "return smoke completed" if success else "return smoke failed",
    }
    if bool(payload.get("debugReturn")):
        response["restartAttempts"] = payload.get("_restartAttempts") or []
    return context.res.json(response)


def run_subtable_clear_smoke(context, payload: Dict[str, Any], request_id: str):
    payload["requestId"] = request_id
    try:
        result = execute_subtable_clear_smoke(payload)
        log_status(context, request_id, "completed" if result.get("success") else "failed", "subtable_clear_smoke", {
            "winningStrategy": result.get("winningStrategy") or "",
            "beforeRowCount": result.get("beforeRowCount"),
            "finalRowCount": result.get("finalRowCount"),
        })
        return context.res.json(result)
    except Exception as err:
        log_status(context, request_id, "failed", "subtable_clear_smoke", {
            "errorMessage": safe_error(err, 500),
        })
        return context.res.json({
            "success": False,
            "status": "failed",
            "requestId": request_id,
            "codeVersion": CODE_VERSION,
            "errorCode": getattr(err, "code", "SUBTABLE_CLEAR_SMOKE_FAILED"),
            "errorMessage": safe_error(err, 500),
            "backgroundMode": False,
            "flowActionExecuted": False,
            "aiReviewExecuted": False,
            "reviewRecordWritten": False,
            "apiAttempts": payload.get("_restartAttempts") or [],
        })


def run_subtable_delete_rule_smoke(context, payload: Dict[str, Any], request_id: str):
    payload["requestId"] = request_id
    try:
        result = execute_subtable_delete_rule_smoke(payload)
        log_status(context, request_id, "completed" if result.get("success") else "failed", "subtable_delete_rule_smoke", {
            "beforeRowCount": result.get("beforeRowCount"),
            "finalRowCount": result.get("finalRowCount"),
            "triggerFieldId": result.get("triggerFieldId") or "",
        })
        return context.res.json(result)
    except Exception as err:
        log_status(context, request_id, "failed", "subtable_delete_rule_smoke", {
            "errorMessage": safe_error(err, 500),
        })
        return context.res.json({
            "success": False,
            "status": "failed",
            "requestId": request_id,
            "codeVersion": CODE_VERSION,
            "errorCode": getattr(err, "code", "SUBTABLE_DELETE_RULE_SMOKE_FAILED"),
            "errorMessage": safe_error(err, 500),
            "backgroundMode": False,
            "flowActionExecuted": False,
            "aiReviewExecuted": False,
            "reviewRecordWritten": False,
            "apiAttempts": payload.get("_restartAttempts") or [],
        })


def run_yida_auth_smoke(context, payload: Dict[str, Any], request_id: str):
    process_instance_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
    user_id = first_non_empty([
        payload.get("userId"),
        payload.get("operateUserId"),
        payload.get("triggerUserId"),
        env_value("YIDA_USER_ID", ""),
    ])
    system_token = env_value("YIDA_SYSTEM_TOKEN", "")
    attempts_payload = {"_restartAttempts": []}
    try:
        if not system_token:
            raise ReviewError("ENV_MISSING", "YIDA_SYSTEM_TOKEN is not configured")
        token = get_dingtalk_access_token()
        if process_instance_id:
            if not user_id:
                raise ReviewError("PARAM_MISSING", "YIDA_USER_ID or triggerUserId is required")
            fetch_dingtalk_yida_operation_records(
                attempts_payload,
                process_instance_id,
                user_id,
                system_token,
                token,
            )
        log_status(context, request_id, "completed", "yida_auth_smoke")
        return context.res.json({
            "success": True,
            "status": "completed",
            "requestId": request_id,
            "codeVersion": CODE_VERSION,
            "message": "Yida OpenAPI credentials are valid",
            "hasSystemToken": bool(env_value("YIDA_SYSTEM_TOKEN", "")),
            "hasToken": bool(token),
            "attempts": attempts_payload.get("_restartAttempts") or [],
        })
    except Exception as err:
        log_status(context, request_id, "failed", "yida_auth_smoke")
        return context.res.json({
            "success": False,
            "status": "failed",
            "requestId": request_id,
            "codeVersion": CODE_VERSION,
            "message": "Yida OpenAPI credentials are invalid",
            "errorMessage": safe_error(err),
            "hasSystemToken": bool(env_value("YIDA_SYSTEM_TOKEN", "")),
            "attempts": attempts_payload.get("_restartAttempts") or [],
        })


def run_dingtalk_token_smoke(context, payload: Dict[str, Any], request_id: str):
    try:
        token = get_dingtalk_access_token()
        log_status(context, request_id, "completed", "dingtalk_token_smoke")
        return context.res.json({
            "success": True,
            "status": "completed",
            "requestId": request_id,
            "codeVersion": CODE_VERSION,
            "message": "DingTalk token smoke completed",
            "hasToken": bool(token),
            "tokenDiagnostics": dingtalk_token_debug_info(),
        })
    except Exception as err:
        log_status(context, request_id, "failed", "dingtalk_token_smoke")
        return context.res.json({
            "success": False,
            "status": "failed",
            "requestId": request_id,
            "codeVersion": CODE_VERSION,
            "message": "DingTalk token smoke failed",
            "errorMessage": safe_error(err, 500),
            "tokenDiagnostics": dingtalk_token_debug_info(),
        })


def run_dingtalk_records_smoke(context, payload: Dict[str, Any], request_id: str):
    process_instance_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
    user_id = first_non_empty([
        payload.get("userId"),
        payload.get("operateUserId"),
        payload.get("triggerUserId"),
        env_value("YIDA_USER_ID", ""),
    ])
    system_token = env_value("YIDA_SYSTEM_TOKEN", "")
    attempts_payload = {"_restartAttempts": []}
    try:
        if not process_instance_id:
            raise ReviewError("PARAM_MISSING", "processInstanceId is required")
        if not user_id:
            raise ReviewError("PARAM_MISSING", "userId/triggerUserId is required")
        if not system_token:
            raise ReviewError("ENV_MISSING", "YIDA_SYSTEM_TOKEN is not configured")
        token = get_dingtalk_access_token()
        data = fetch_dingtalk_yida_operation_records(attempts_payload, process_instance_id, user_id, system_token, token)
        records = normalize_rows(data)
        resolve_payload = {"processInstanceId": process_instance_id}
        resolved_context = resolve_restart_context_from_operation_records(resolve_payload, records)
        log_status(context, request_id, "completed", "dingtalk_records_smoke")
        return context.res.json({
            "success": True,
            "status": "completed",
            "requestId": request_id,
            "codeVersion": CODE_VERSION,
            "message": "DingTalk operationRecords smoke completed",
            "recordCount": len(records),
            "recordSummaries": summarize_operation_records(records),
            "resolvedRestartContext": mask_restart_context(resolved_context),
            "tokenDiagnostics": dingtalk_token_debug_info(),
            "requestDiagnostics": {
                "appType": str(payload.get("appType") or APP_TYPE_DEFAULT),
                "processInstanceId": process_instance_id,
                "userId": user_id,
                "systemToken": mask_identifier(system_token),
                "systemTokenLength": len(system_token),
            },
            "attempts": (attempts_payload.get("_restartAttempts") or []) + (resolve_payload.get("_restartAttempts") or []),
        })
    except Exception as err:
        log_status(context, request_id, "failed", "dingtalk_records_smoke")
        return context.res.json({
            "success": False,
            "status": "failed",
            "requestId": request_id,
            "codeVersion": CODE_VERSION,
            "message": "DingTalk operationRecords smoke failed",
            "errorMessage": safe_error(err, 500),
            "tokenDiagnostics": dingtalk_token_debug_info(),
            "requestDiagnostics": {
                "appType": str(payload.get("appType") or APP_TYPE_DEFAULT),
                "processInstanceId": process_instance_id,
                "userId": user_id,
                "systemToken": mask_identifier(system_token),
                "systemTokenLength": len(system_token),
            },
            "attempts": attempts_payload.get("_restartAttempts") or [],
        })


def start_background_review(payload: Dict[str, Any], review_count: int, return_modify_count: int) -> None:
    start_detached_thread(background_review_job, clone_payload(payload), review_count, return_modify_count)


def start_detached_thread(target, *args) -> None:
    thread = threading.Thread(target=target, args=args)
    thread.daemon = False
    thread.start()


def clone_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    try:
        return json.loads(json.dumps(payload, ensure_ascii=False))
    except Exception:
        return dict(payload)


def background_review_job(payload: Dict[str, Any], review_count: int, return_modify_count: int) -> None:
    request_id = str(payload.get("requestId") or "unknown")
    log_background(request_id, "started", "background_review")
    try:
        entered_request = enter_request_once(request_id)
        if not entered_request and not payload.get("_trialLeaseResumed"):
            log_background(request_id, "completed", "duplicate_in_flight")
            return
        if payload.get("mode") == "formal":
            log_background(request_id, "running", "hydrate_formal_start")
            hydrate_formal_payload(payload)
            log_background(request_id, "running", "hydrate_formal_done")
        log_background(request_id, "running", "idempotency_check_start", idempotency_log_detail(payload))
        idempotent = build_idempotent_result_if_done(payload)
        if idempotent:
            log_background(request_id, "completed", "idempotent", {
                "recordId": idempotent.get("recordId"),
                "forceReview": False,
            })
            return
        parsed = run_ai_review_pipeline(payload, request_id=request_id)
        apply_deterministic_reviews(payload, parsed)
        log_background(request_id, "running", "ai_parse_done", review_detail_count_log_detail(parsed, payload))
        log_background(request_id, "running", "persist_success_start")
        result = persist_success(payload, parsed, review_count, return_modify_count)
        result_log_status, result_log_code = review_result_log_status_and_code(result, payload)
        log_background(request_id, result_log_status, result_log_code, review_detail_count_log_detail(parsed, payload))
        log_success_diagnostics(None, request_id, result, payload)
    except Exception as err:
        error_code = getattr(err, "code", "UNEXPECTED_ERROR")
        log_background(request_id, "failed", error_code)
        try:
            handle_failure(SilentContext(), payload, request_id, err)
            log_background(request_id, "completed", "failure_handler_done")
        except Exception as failure_err:
            log_background(request_id, "failed", getattr(failure_err, "code", "FAILURE_HANDLER_ERROR"))
    finally:
        leave_request_once(request_id)


def background_smoke_job(payload: Dict[str, Any], request_id: str, sleep_seconds: int) -> None:
    log_background(request_id, "started", "background_smoke")
    try:
        time.sleep(sleep_seconds)
        callback_url = str(payload.get("callbackUrl") or "").strip()
        smoke_result = {
            "success": True,
            "status": "completed",
            "requestId": request_id,
            "message": "background smoke finished",
            "sleepSeconds": sleep_seconds,
            "completedAt": current_time_ms(),
        }
        if callback_url:
            http_post(
                callback_url,
                headers={"Content-Type": "application/json"},
                json_body=smoke_result,
                timeout_seconds=HTTP_TIMEOUT_SECONDS,
            )
        if truthy(payload.get("writeReviewRecord")) or env_bool("BACKGROUND_SMOKE_WRITE_RECORD", False):
            smoke_payload = build_smoke_record_payload(payload, request_id)
            parsed = build_smoke_record_result()
            create_review_record(smoke_payload, parsed, current_time_ms(), "审查完成", 1)
        log_background(request_id, "completed", "background_smoke")
    except Exception as err:
        log_background(request_id, "failed", getattr(err, "code", "BACKGROUND_SMOKE_FAILED"))


def build_smoke_record_payload(payload: Dict[str, Any], request_id: str) -> Dict[str, Any]:
    smoke_payload = clone_payload(payload)
    smoke_payload["mode"] = "trial"
    smoke_payload["requestId"] = request_id
    smoke_payload["appType"] = str(smoke_payload.get("appType") or APP_TYPE_DEFAULT)
    smoke_payload["documentType"] = str(smoke_payload.get("documentType") or "请示")
    smoke_payload["documentTitle"] = str(smoke_payload.get("documentTitle") or "CHFAAS background smoke")
    smoke_payload["bodyText"] = "background smoke"
    return smoke_payload


def build_smoke_record_result() -> Dict[str, Any]:
    return {
        "reviewConclusion": "通过",
        "riskSummary": "background smoke completed",
        "redCount": 0,
        "yellowCount": 0,
        "blueCount": 0,
        "details": [],
    }


def log_background(request_id: str, status: str, code: str, detail: Optional[Dict[str, Any]] = None) -> None:
    try:
        message = {
            "requestId": request_id or "unknown",
            "status": status,
            "code": code,
            "codeVersion": CODE_VERSION,
        }
        if isinstance(detail, dict):
            message.update(safe_log_detail(detail))
        print(json.dumps(message, ensure_ascii=False))
    except Exception:
        pass


def safe_log_detail(detail: Dict[str, Any]) -> Dict[str, Any]:
    safe: Dict[str, Any] = {}
    for key, value in (detail or {}).items():
        safe[str(key)] = safe_log_value(value)
    return safe


def safe_log_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return redact_secret_text(value)[:200]
    if isinstance(value, dict):
        return {str(k): safe_log_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [safe_log_value(item) for item in value[:20]]
    return redact_secret_text(str(value))[:200]


def build_received_identity_log(payload: Dict[str, Any]) -> Dict[str, Any]:
    source_id = first_non_empty([
        payload.get("sourceFormInstId"),
        payload.get("formInstId"),
        payload.get("formInstanceId"),
        payload.get("sourceInstanceId"),
    ])
    process_id = first_received_process_instance_id(payload)
    url_process_id = process_id_from_detail_url(payload)
    return {
        "sourceFormInstId": mask_identifier(str(payload.get("sourceFormInstId") or "")),
        "formInstId": mask_identifier(str(payload.get("formInstId") or "")),
        "formInstanceId": mask_identifier(str(payload.get("formInstanceId") or "")),
        "sourceInstanceId": mask_identifier(str(payload.get("sourceInstanceId") or "")),
        "processInstanceId": mask_identifier(str(payload.get("processInstanceId") or "")),
        "procInsId": mask_identifier(str(payload.get("procInsId") or "")),
        "procInstId": mask_identifier(str(payload.get("procInstId") or "")),
        "processDetailUrlProcInsId": mask_identifier(url_process_id),
        "receivedSourceEqualsProcess": bool(source_id and process_id and str(source_id) == str(process_id)),
        "hasDistinctReceivedSourceFormInstId": bool(source_id and process_id and str(source_id) != str(process_id)),
        "sourceEqualsProcessAllowed": source_form_id_equal_process_id_is_allowed(payload, "", str(source_id or "")),
        "sourceFormInstIdSource": str(payload.get("sourceFormInstIdSource") or ""),
        "payloadKeys": sorted([str(key) for key in payload.keys() if not str(key).startswith("_")])[:80],
    }


def first_received_process_instance_id(payload: Dict[str, Any]) -> str:
    return first_non_empty([
        payload.get("processInstanceId"),
        payload.get("procInsId"),
        payload.get("procInstanceId"),
        payload.get("procInstId"),
        payload.get("processInstId"),
        process_id_from_detail_url(payload),
    ])


def parse_request_payload(context) -> Dict[str, Any]:
    raw_body = getattr(getattr(context, "req", None), "body", None) or {}
    try:
        data = parse_json_like(raw_body)
    except ReviewError:
        return parse_plain_execution_body(raw_body)

    if isinstance(data, dict) and "body" in data:
        try:
            nested = parse_json_like(data.get("body"))
        except ReviewError:
            nested = parse_plain_execution_body(data.get("body"))
        if isinstance(nested, list) and len(nested) == 1 and isinstance(nested[0], dict):
            return nested[0]
        if isinstance(nested, dict):
            return nested

    if isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict):
        return data[0]
    if isinstance(data, dict):
        return data
    raise ReviewError("BAD_REQUEST", "Request body must be a JSON object")


def parse_plain_execution_body(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        return {}
    if text in ("${formInstId}", "formInstId", "form_inst_id"):
        raise ReviewError("BAD_REQUEST", "sourceFormInstId was not resolved by integration automation")
    if text.startswith("{"):
        parsed = parse_lax_object_text(text)
        if parsed:
            return parsed
    if "|||" in text and "=" in text:
        parsed = parse_delimited_kv_text(text)
        if parsed:
            return parsed
    return {
        "mode": "formal",
        "requestId": "formal-" + text,
        "appType": APP_TYPE_DEFAULT,
        "sourceFormInstId": text,
        "targetActivityId": "sid-restartevent",
    }


def looks_like_process_instance_id(value: str) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    return bool(re.match(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", text))


def parse_lax_object_text(text: str) -> Dict[str, Any]:
    body = text.strip().strip("{}").strip()
    if not body:
        return {}
    payload: Dict[str, Any] = {}
    for part in body.split(","):
        if ":" not in part:
            continue
        key, value = part.split(":", 1)
        key = key.strip().strip('"').strip("'")
        value = value.strip().strip('"').strip("'")
        if key:
            payload[key] = value
    return payload


def parse_delimited_kv_text(text: str) -> Dict[str, Any]:
    payload: Dict[str, Any] = {}
    for part in str(text or "").split("|||"):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        key = key.strip()
        if key:
            payload[key] = value.strip()
    return payload


def parse_json_like(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return {}
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise ReviewError("BAD_JSON", "Request body is not valid JSON") from exc
    return value


def ensure_request_id(payload: Dict[str, Any]) -> str:
    request_id = str(payload.get("requestId") or "").strip()
    if not request_id:
        request_id = "odr-" + uuid.uuid4().hex
        payload["requestId"] = request_id
    return request_id


def validate_payload(payload: Dict[str, Any]) -> None:
    mode = payload.get("mode")
    if mode not in ("trial", "formal"):
        raise ReviewError("BAD_MODE", "mode must be trial or formal")

    required = [
        "requestId",
        "appType",
        "documentType",
        "documentTitle",
        "bodyText",
    ]
    if mode != "formal":
        required.append("triggerUserId")
    if mode == "formal":
        required.extend(["sourceFormUuid"])

    missing = [key for key in required if not str(payload.get(key) or "").strip()]
    if mode == "formal" and not formal_payload_has_strong_identity(payload):
        missing.append("sourceFormInstId or processInstanceId")
    if missing:
        raise ReviewError("MISSING_FIELD", "Missing required field: " + ", ".join(missing))


def formal_payload_has_strong_identity(payload: Dict[str, Any]) -> bool:
    return bool(first_non_empty([
        payload.get("sourceFormInstId"),
        payload.get("formInstId"),
        payload.get("sourceInstanceId"),
        payload.get("formInstanceId"),
        payload.get("processInstanceId"),
        payload.get("procInsId"),
        payload.get("procInstanceId"),
        payload.get("procInstId"),
        payload.get("processDetailUrl"),
        payload.get("detailUrl"),
    ]))


def formal_payload_has_lookup_identity(payload: Dict[str, Any]) -> bool:
    return bool(first_non_empty([
        payload.get("sourceFormInstId"),
        payload.get("formInstId"),
        payload.get("sourceInstanceId"),
        payload.get("formInstanceId"),
        payload.get("processInstanceId"),
        payload.get("procInsId"),
        payload.get("procInstanceId"),
        payload.get("procInstId"),
        payload.get("processDetailUrl"),
        payload.get("detailUrl"),
        payload.get("documentNo"),
        payload.get("docNo"),
        payload.get("serialNo"),
        payload.get("serialNumber"),
    ]))


def hydrate_formal_payload(payload: Dict[str, Any]) -> None:
    if payload.get("mode") != "formal":
        return

    payload["appType"] = str(payload.get("appType") or APP_TYPE_DEFAULT)
    normalize_formal_aliases(payload)
    source_form_uuid = str(payload.get("sourceFormUuid") or "").strip()
    preloaded_source_instance: Optional[Dict[str, Any]] = None
    if not source_form_uuid and str(
        payload.get("sourceFormInstId")
        or payload.get("formInstId")
        or payload.get("processInstanceId")
        or payload.get("procInstId")
        or ""
    ).strip():
        preloaded_source_instance = fetch_source_instance(payload)
        payload["_sourceInstance"] = preloaded_source_instance
        source_form_uuid = find_first_value(preloaded_source_instance, [
            "sourceFormUuid",
            "formUuid",
            "formId",
            "__masterdata_form_uuid",
        ])
        if source_form_uuid:
            payload["sourceFormUuid"] = source_form_uuid

    if source_form_uuid in FORM_UUID_DOCUMENT_TYPES and not str(payload.get("documentType") or "").strip():
        payload["documentType"] = FORM_UUID_DOCUMENT_TYPES[source_form_uuid]

    source_fields = get_source_field_config(payload)
    apply_direct_form_payload(payload, source_fields)
    if needs_source_hydration(payload) or needs_runtime_context_hydration(payload):
        source_instance = preloaded_source_instance or fetch_source_instance(payload)
        payload["_sourceInstance"] = source_instance
        form_data = extract_source_form_data(source_instance, source_fields)
        if not form_data:
            raise ReviewError("SOURCE_DATA_MISSING", "Unable to read source form data")
        payload["_sourceFormData"] = form_data
        apply_source_form_data(payload, form_data, source_fields)
        if not str(payload.get("sourceFormInstId") or "").strip():
            form_inst_id = find_first_value(source_instance, ["formInstId", "formInstanceId", "instanceId"])
            if form_inst_id:
                payload["sourceFormInstId"] = form_inst_id
        apply_runtime_context(payload, source_instance, form_data, source_fields)
        payload["_sourceHydrated"] = True

    if not str(payload.get("bodyText") or "").strip() and payload.get("_bodyRichText") is not None:
        payload["bodyText"] = rich_text_to_plain_text(payload.get("_bodyRichText"))

    if not str(payload.get("documentTitle") or "").strip() or not str(payload.get("bodyText") or "").strip():
        raise ReviewError("DOCUMENT_CONTENT_MISSING", "Document title or body text is missing")

    if should_resolve_official_identity(payload):
        try:
            resolve_official_process_context(payload, False)
        except Exception as exc:
            error = safe_error(exc, 500)
            if not optional_identity_lookup_error(error):
                payload.setdefault("_warnings", []).append(
                    "official identity lookup skipped: {}".format(error)
                )


def should_resolve_official_identity(payload: Dict[str, Any]) -> bool:
    if payload.get("mode") != "formal":
        return False
    if not str(payload.get("sourceFormUuid") or payload.get("formUuid") or "").strip():
        return False
    if str(payload.get("sourceFormInstId") or payload.get("formInstId") or "").strip() and str(
        payload.get("processInstanceId") or payload.get("procInstId") or ""
    ).strip():
        return False
    if formal_payload_has_strong_identity(payload):
        return True
    return env_bool("YIDA_ALLOW_DOCUMENT_NO_ONLY_LOOKUP", False) and formal_payload_has_lookup_identity(payload)


def optional_identity_lookup_error(error: str) -> bool:
    text = str(error or "")
    return (
        "YIDA_USER_ID" in text
        or "triggerUserId is required" in text
        or "YIDA_SYSTEM_TOKEN" in text
        or "not configured" in text
    )


def normalize_formal_aliases(payload: Dict[str, Any]) -> None:
    normalize_process_detail_url_aliases(payload)
    if not str(payload.get("sourceFormUuid") or "").strip():
        source_form_uuid = first_non_empty([
            payload.get("formUuid"),
            payload.get("__masterdata_form_uuid"),
            payload.get("form_uuid"),
            payload.get("表单标识"),
            payload.get("表单ID"),
            payload.get("表单编码"),
        ])
        if source_form_uuid:
            payload["sourceFormUuid"] = source_form_uuid
    if not str(payload.get("sourceFormInstId") or "").strip():
        source_inst_id = first_non_empty([
            payload.get("sourceInstanceId"),
            payload.get("formInstId"),
            payload.get("formInstanceId"),
            payload.get("__masterdata_form_inst_id"),
            payload.get("form_inst_id"),
            payload.get("表单实例ID"),
            payload.get("表单实例Id"),
            payload.get("表单实例id"),
            payload.get("表单唯一标识"),
        ])
        if source_inst_id:
            payload["sourceFormInstId"] = source_inst_id
    if not str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip():
        proc_inst_id = first_non_empty([
            payload.get("procInsId"),
            payload.get("procInstanceId"),
            payload.get("BPMS_GIVEN_PROC_INST_ID"),
            payload.get("procInstId"),
            payload.get("processInstId"),
            payload.get("流程实例ID"),
            payload.get("流程实例Id"),
            payload.get("流程实例id"),
            payload.get("流程实例 ID"),
            payload.get("流程实例标识"),
        ])
        if proc_inst_id:
            payload["processInstanceId"] = proc_inst_id
    if not str(payload.get("documentNo") or "").strip():
        document_no = first_non_empty([
            payload.get("docNo"),
            payload.get("serialNo"),
            payload.get("serialNumber"),
            payload.get("公文编号"),
            payload.get("编号"),
        ])
        if document_no:
            payload["documentNo"] = document_no
            payload["documentNoSource"] = document_no_alias_source(payload, document_no)
    if not str(payload.get("bodyText") or "").strip():
        content = first_non_empty([
            payload.get("content"),
            payload.get("body"),
            payload.get("text"),
            payload.get("正文"),
            payload.get("正文内容"),
        ])
        if content:
            payload["bodyText"] = content
    if not str(payload.get("triggerUserId") or "").strip():
        submitter = first_non_empty([
            payload.get("submitter"),
            payload.get("originator"),
            payload.get("creator"),
            payload.get("发起人"),
            payload.get("提交人"),
        ])
        if submitter:
            payload["triggerUserId"] = submitter
    if not str(payload.get("documentTitle") or "").strip():
        title = first_non_empty([
            payload.get("公文标题"),
            payload.get("标题"),
        ])
        if title:
            payload["documentTitle"] = title
    if not str(payload.get("summary") or "").strip():
        summary = first_non_empty([
            payload.get("摘要"),
            payload.get("事由"),
        ])
        if summary:
            payload["summary"] = summary


def normalize_process_detail_url_aliases(payload: Dict[str, Any]) -> None:
    detail_url = first_non_empty([
        payload.get("processDetailUrl"),
        payload.get("detailUrl"),
        payload.get("formDetailUrl"),
        payload.get("url"),
        payload.get("流程详情页链接"),
        payload.get("流程详情链接"),
        payload.get("详情页链接"),
    ])
    if not detail_url:
        return
    parsed = urlparse(detail_url)
    query = parse_qs(parsed.query)
    proc_ins_id = first_non_empty([
        first_query_value(query, "procInsId"),
        first_query_value(query, "processInstanceId"),
        first_query_value(query, "procInstId"),
    ])
    if proc_ins_id:
        existing_process_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
        if existing_process_id and existing_process_id != proc_ins_id:
            append_restart_attempt(payload, {
                "stage": "processIdOverride",
                "reason": "detailUrl procInsId overrides payload processInstanceId",
                "previousProcessInstanceId": mask_identifier(existing_process_id),
                "processInstanceId": mask_identifier(proc_ins_id),
            })
        payload["processInstanceId"] = proc_ins_id
        payload["processInstanceIdSource"] = "url.procInsId"
        clear_source_form_instance_aliases_equaling_process_id(payload, proc_ins_id)
    path_parts = [part for part in parsed.path.split("/") if part]
    if path_parts:
        if not str(payload.get("appType") or "").strip() and path_parts[0].startswith("APP_"):
            payload["appType"] = path_parts[0]
        for part in path_parts:
            if part.startswith("FORM-") and not str(payload.get("sourceFormUuid") or payload.get("formUuid") or "").strip():
                payload["sourceFormUuid"] = part
                break


def document_no_alias_source(payload: Dict[str, Any], document_no: str = "") -> str:
    doc_no = str(document_no or payload.get("documentNo") or "").strip()
    candidates = (
        ("documentNo", payload.get("documentNo")),
        ("docNo", payload.get("docNo")),
        ("serialNo", payload.get("serialNo")),
        ("serialNumber", payload.get("serialNumber")),
        ("公文编号", payload.get("公文编号")),
        ("编号", payload.get("编号")),
    )
    for key, value in candidates:
        if str(value or "").strip() and (not doc_no or str(value or "").strip() == doc_no):
            return "payload.{}".format(key)
    return "payload.documentNo" if doc_no else ""


def document_no_log_source(payload: Dict[str, Any]) -> str:
    configured = str(payload.get("documentNoSource") or "").strip()
    if configured:
        return configured
    return document_no_alias_source(payload)


def source_form_id_equal_process_id_is_allowed(payload: Dict[str, Any], key: str = "", value: str = "") -> bool:
    form_uuid = str(payload.get("sourceFormUuid") or payload.get("formUuid") or "").strip()
    trigger_source = str(payload.get("triggerSource") or payload.get("reviewTrigger") or "").strip()
    mode = str(payload.get("mode") or "").strip()
    source_value = str(value or payload.get(key) or "").strip() if key else str(value or "").strip()
    process_instance_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
    if not source_value or not process_instance_id or source_value != process_instance_id:
        return False
    return (
        mode == "formal"
        and bool(form_uuid)
        and trigger_source in ("yida_process_connector", "process_connector")
    )


def clear_source_form_instance_aliases_equaling_process_id(payload: Dict[str, Any], process_instance_id: str) -> None:
    process_id = str(process_instance_id or "").strip()
    if not process_id:
        return
    for key in (
        "sourceFormInstId",
        "formInstId",
        "sourceInstanceId",
        "formInstanceId",
        "__masterdata_form_inst_id",
        "form_inst_id",
        "表单实例ID",
        "表单实例Id",
        "表单实例id",
        "表单唯一标识",
    ):
        if (
            str(payload.get(key) or "").strip() == process_id
            and not source_form_id_equal_process_id_is_allowed(payload, key, process_id)
        ):
            payload.pop(key, None)


def source_form_inst_id_equals_process_instance_id(payload: Dict[str, Any], candidate: str = "") -> bool:
    source_inst_id = str(candidate or payload.get("sourceFormInstId") or payload.get("formInstId") or "").strip()
    process_instance_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
    return bool(source_inst_id and process_instance_id and source_inst_id == process_instance_id)


def first_query_value(query: Dict[str, List[str]], key: str) -> str:
    values = query.get(key) or []
    if values:
        return str(values[0] or "").strip()
    return ""


def apply_direct_form_payload(payload: Dict[str, Any], source_fields: Dict[str, str]) -> None:
    form_data = extract_source_form_data(payload, source_fields)
    if form_data:
        payload["_sourceFormData"] = form_data
        apply_source_form_data(payload, form_data, source_fields)
        source_instance = payload.get("_sourceInstance")
        if not str(payload.get("sourceFormInstId") or "").strip():
            form_inst_id = find_first_value(source_instance, ["formInstId", "formInstanceId", "instanceId"])
            if form_inst_id:
                payload["sourceFormInstId"] = form_inst_id
        apply_process_runtime_context(payload, source_instance)
        payload["_sourceHydrated"] = True
    if not str(payload.get("documentTitle") or "").strip():
        payload["documentTitle"] = simple_text_value(payload.get("title"))
    if not str(payload.get("summary") or "").strip():
        payload["summary"] = simple_text_value(payload.get("abstract"))
    body_rich_text = first_non_empty([
        payload.get("bodyRichText"),
        payload.get("richText"),
        payload.get("editorBody"),
    ])
    if body_rich_text and payload.get("_bodyRichText") is None:
        payload["_bodyRichText"] = body_rich_text
    if not str(payload.get("bodyText") or "").strip() and payload.get("_bodyRichText") is not None:
        payload["bodyText"] = rich_text_to_plain_text(payload.get("_bodyRichText"))
    normalize_direct_body_text(payload)
    if (
        str(payload.get("sourceFormUuid") or "").strip()
        and str(payload.get("documentTitle") or "").strip()
        and str(payload.get("bodyText") or "").strip()
    ):
        payload["_sourceHydrated"] = True


def normalize_direct_body_text(payload: Dict[str, Any]) -> None:
    body_text = payload.get("bodyText")
    if not isinstance(body_text, str):
        return
    text = body_text.strip()
    if not text or text[0] not in "[{":
        return
    parsed = try_parse_json(text)
    if parsed is None:
        return
    plain = rich_text_to_plain_text(parsed)
    if plain:
        payload["bodyText"] = plain


def needs_source_hydration(payload: Dict[str, Any]) -> bool:
    if payload.get("_sourceHydrated") is True:
        return False
    for key in ("documentTitle", "summary", "bodyText", "documentNo"):
        if not str(payload.get(key) or "").strip():
            return True
    return False


def needs_runtime_context_hydration(payload: Dict[str, Any]) -> bool:
    if payload.get("_sourceHydrated") is True:
        return False
    runtime_keys = [
        "triggerUserId",
        "notifyDrafterUserId",
        "notifyReviewerUserIds",
        "formDetailUrl",
        "processInstanceId",
        "procInstId",
        "taskId",
        "currentActivityId",
    ]
    return any(not value_has_content(payload.get(key)) for key in runtime_keys)


def get_source_field_config(payload: Dict[str, Any]) -> Dict[str, str]:
    form_uuid = str(payload.get("sourceFormUuid") or "").strip()
    if form_uuid in FORM_SOURCE_FIELDS:
        return FORM_SOURCE_FIELDS[form_uuid]
    document_type = str(payload.get("documentType") or "")
    form_uuid = form_uuid_for_document_type(document_type)
    if form_uuid in FORM_SOURCE_FIELDS:
        return FORM_SOURCE_FIELDS[form_uuid]
    raise ReviewError("UNKNOWN_FORM", "Unsupported source form")


def form_uuid_for_document_type(document_type: Any) -> str:
    return DOCUMENT_TYPE_FORM_UUIDS.get(str(document_type or "").strip(), "")


def trusted_source_form_instance_id(payload: Dict[str, Any]) -> str:
    process_instance_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
    for key in ("sourceFormInstId", "formInstId", "formInstanceId", "sourceInstanceId"):
        value = str(payload.get(key) or "").strip()
        if value and (value != process_instance_id or source_form_id_equal_process_id_is_allowed(payload, key, value)):
            payload["sourceFormInstId"] = value
            payload["formInstId"] = value
            if not str(payload.get("sourceFormInstIdSource") or "").strip():
                payload["sourceFormInstIdSource"] = "payload.{}".format(key)
            return value
    return ""


def source_form_instance_id_equaling_process_id(payload: Dict[str, Any]) -> Tuple[str, str]:
    process_instance_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
    if not process_instance_id:
        return "", ""
    for key in ("sourceFormInstId", "formInstId", "formInstanceId", "sourceInstanceId"):
        value = str(payload.get(key) or "").strip()
        if value and value == process_instance_id and not source_form_id_equal_process_id_is_allowed(payload, key, value):
            return key, value
    return "", ""


def raise_invalid_source_form_instance_id(payload: Dict[str, Any], key: str, value: str) -> None:
    process_instance_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
    append_restart_attempt(payload, {
        "stage": "sourceFormInstIdResolve",
        "result": "invalid",
        "errorCode": "SOURCE_FORM_INST_ID_INVALID",
        "reason": "{} equals processInstanceId".format(key or "sourceFormInstId"),
        "sourceFormInstId": mask_identifier(value),
        "processInstanceId": mask_identifier(process_instance_id),
    })
    raise ReviewError(
        "SOURCE_FORM_INST_ID_INVALID",
        "{} equals processInstanceId. Connector must pass the real form instance id, not procInsId.".format(
            key or "sourceFormInstId"
        ),
    )


def fetch_source_instance(payload: Dict[str, Any]) -> Dict[str, Any]:
    app_type = str(payload.get("appType") or APP_TYPE_DEFAULT)
    process_instance_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
    form_inst_id = trusted_source_form_instance_id(payload)

    if form_inst_id and env_bool("DINGTALK_YIDA_SOURCE_INSTANCE_ENABLED", True):
        try:
            return fetch_dingtalk_yida_form_instance_by_id(payload, form_inst_id)
        except Exception as form_exc:
            payload.setdefault("_warnings", []).append(
                "official form instance fetch failed: {}".format(safe_error(form_exc, 500))
            )

    bad_source_key, bad_source_id = source_form_instance_id_equaling_process_id(payload)
    if bad_source_id:
        raise_invalid_source_form_instance_id(payload, bad_source_key, bad_source_id)

    if process_instance_id:
        official_error = ""
        if env_bool("DINGTALK_YIDA_SOURCE_INSTANCE_ENABLED", True):
            try:
                return fetch_dingtalk_yida_process_instance(payload, process_instance_id)
            except Exception as exc:
                official_error = safe_error(exc, 500)
                payload.setdefault("_warnings", []).append(
                    "official source instance fetch failed: {}".format(official_error)
                )
                if not form_inst_id:
                    payload.setdefault("_warnings", []).append("processInstanceId was not reused as sourceFormInstId")
        try:
            if form_inst_id:
                data = yida_get(app_type, "/dingtalk/web/{}/v1/form/getFormDataById.json".format(app_type), {
                    "formInstId": form_inst_id,
                })
            else:
                data = yida_get(app_type, "/dingtalk/web/{}/v1/process/getInstanceById.json".format(app_type), {
                    "processInstanceId": process_instance_id,
                })
        except Exception as exc:
            if official_error:
                raise ReviewError(
                    "SOURCE_FETCH_FAILED",
                    "fetch source instance failed: official OpenAPI failed: {}; legacy web failed: {}".format(
                        official_error,
                        safe_error(exc, 500),
                    ),
                ) from exc
            raise
    elif form_inst_id:
        data = yida_get(app_type, "/dingtalk/web/{}/v1/form/getFormDataById.json".format(app_type), {
            "formInstId": form_inst_id,
        })
    else:
        raise ReviewError("SOURCE_INSTANCE_MISSING", "sourceFormInstId or processInstanceId is required")

    ensure_yida_success(data, "fetch source instance")
    return data


def apply_source_form_data(payload: Dict[str, Any], form_data: Dict[str, Any], source_fields: Dict[str, str]) -> None:
    if not str(payload.get("documentTitle") or "").strip():
        payload["documentTitle"] = simple_text_value(form_data.get(source_fields["documentTitle"]))
    if not str(payload.get("summary") or "").strip():
        payload["summary"] = simple_text_value(form_data.get(source_fields["summary"]))
    if not str(payload.get("documentNo") or "").strip():
        payload["documentNo"] = simple_text_value(form_data.get(source_fields["documentNo"]))
        if payload.get("documentNo"):
            payload["documentNoSource"] = "sourceFormData.{}".format(source_fields["documentNo"])
    if form_data.get(source_fields["bodyRichText"]) is not None:
        payload["_bodyRichText"] = form_data.get(source_fields["bodyRichText"])
    if not str(payload.get("bodyText") or "").strip():
        payload["bodyText"] = rich_text_to_plain_text(payload.get("_bodyRichText"))
    attachment_field = source_fields.get("attachments")
    if attachment_field and form_data.get(attachment_field) is not None and not extract_attachment_titles(payload.get("attachmentTitles")):
        attachment_titles = extract_attachment_titles(form_data.get(attachment_field))
        if attachment_titles:
            payload["attachmentTitles"] = attachment_titles
    if not value_has_content(payload.get("aiReviewCount")) and source_fields.get("reviewCount"):
        payload["aiReviewCount"] = to_int(form_data.get(source_fields["reviewCount"]))
    if not value_has_content(payload.get("reviewCount")) and source_fields.get("reviewCount"):
        payload["reviewCount"] = to_int(form_data.get(source_fields["reviewCount"]))
    if not value_has_content(payload.get("aiReturnModifyCount")) and source_fields.get("returnModifyCount"):
        payload["aiReturnModifyCount"] = to_int(form_data.get(source_fields["returnModifyCount"]))
    if not value_has_content(payload.get("returnModifyCount")) and source_fields.get("returnModifyCount"):
        payload["returnModifyCount"] = to_int(form_data.get(source_fields["returnModifyCount"]))
    apply_source_initiator_context(payload, form_data, source_fields)
    apply_source_ai_writeback_state(payload, form_data)


def apply_source_initiator_context(
    payload: Dict[str, Any],
    form_data: Dict[str, Any],
    source_fields: Dict[str, str],
) -> None:
    drafter_field = source_fields.get("drafter", "")
    department_field = source_fields.get("drafterDepartment", "")
    initiator_ids = extract_form_entity_ids(form_data, drafter_field, "user")
    department_ids = extract_form_entity_ids(form_data, department_field, "department")

    if not value_has_content(payload.get("initiatorUserId")) and initiator_ids:
        payload["initiatorUserId"] = initiator_ids[0]
    if not value_has_content(payload.get("initiatorName")) and drafter_field:
        payload["initiatorName"] = simple_text_value(form_data.get(drafter_field))
    if not value_has_content(payload.get("initiatorDeptId")) and department_ids:
        payload["initiatorDeptId"] = department_ids[0]
    if not value_has_content(payload.get("initiatorDeptName")) and department_field:
        payload["initiatorDeptName"] = normalize_top_level_department(
            simple_text_value(form_data.get(department_field))
        )

    if not value_has_content(payload.get("initiatorUserId")):
        append_initiator_warning(payload, "initiator_user_missing", drafter_field)
    if not value_has_content(payload.get("initiatorDeptName")):
        append_initiator_warning(payload, "initiator_department_missing", department_field)


def extract_form_entity_ids(form_data: Dict[str, Any], field_id: str, entity_type: str) -> List[str]:
    if not field_id:
        return []
    candidates = [
        form_data.get(field_id + "_id"),
        form_data.get(field_id + "Id"),
        form_data.get(field_id + "_value"),
        form_data.get(field_id),
    ]
    for candidate in candidates:
        values = extract_department_ids(candidate) if entity_type == "department" else extract_user_ids(candidate)
        if values:
            return values
    return []


def append_initiator_warning(payload: Dict[str, Any], code: str, source_field: str) -> None:
    warning = "{}: sourceField={}".format(code, source_field or "unmapped")
    warnings = payload.setdefault("_warnings", [])
    if warning not in warnings:
        warnings.append(warning)


def normalize_top_level_department(value: Any) -> str:
    text = simple_text_value(value).strip()
    if not text:
        return ""
    parts = re.split(r"\s*(?:-|—|–|/|／|>|＞|→|\r?\n)\s*", text, maxsplit=1)
    return parts[0].strip() if parts else text


def apply_source_ai_writeback_state(payload: Dict[str, Any], form_data: Dict[str, Any]) -> None:
    try:
        fields = get_form_config(payload)
    except Exception:
        return
    state: Dict[str, Any] = {}
    for key in (
        "status",
        "conclusion",
        "riskSummary",
        "riskStats",
        "redCount",
        "yellowCount",
        "blueCount",
        "reviewTime",
        "recordId",
        "aiRiskDetailCount",
        "detailTable",
    ):
        field_id = fields.get(key)
        if field_id and field_id in form_data:
            state[key] = form_data.get(field_id)
    if state:
        payload["_sourceAiWritebackState"] = state
    detail_table = fields.get("detailTable")
    if detail_table and isinstance(form_data.get(detail_table), list):
        payload["_sourceAiDetailRows"] = form_data.get(detail_table)


def apply_runtime_context(
    payload: Dict[str, Any],
    source_instance: Dict[str, Any],
    form_data: Dict[str, Any],
    source_fields: Dict[str, str],
) -> None:
    apply_process_runtime_context(payload, source_instance)

    if not value_has_content(payload.get("processInstanceId")) or not value_has_content(payload.get("taskId")):
        try:
            resolve_official_process_context(payload, True)
        except Exception as exc:
            payload.setdefault("_warnings", []).append(
                "runtime context hydration failed: {}".format(safe_error(exc))
            )
            try:
                runtime_context = fetch_process_runtime_context(payload, source_instance, form_data)
                if runtime_context:
                    apply_process_runtime_context(payload, runtime_context)
            except Exception as legacy_exc:
                payload.setdefault("_warnings", []).append(
                    "legacy runtime context hydration failed: {}".format(safe_error(legacy_exc))
                )

    if not str(payload.get("sourceFormInstId") or payload.get("formInstId") or "").strip():
        form_inst_id = find_first_value(source_instance, ["formInstId", "formInstanceId", "instanceId"])
        if form_inst_id:
            payload["sourceFormInstId"] = form_inst_id

    drafter_ids = extract_user_ids(form_data.get(source_fields.get("drafter", "")))
    reviewer_ids = extract_user_ids(form_data.get(source_fields.get("reviewer", "")))
    if not value_has_content(payload.get("notifyDrafterUserId")) and drafter_ids:
        payload["notifyDrafterUserId"] = drafter_ids[0]
    if not value_has_content(payload.get("notifyReviewerUserIds")) and reviewer_ids:
        payload["notifyReviewerUserIds"] = reviewer_ids
    if not value_has_content(payload.get("triggerUserId")):
        payload["triggerUserId"] = first_non_empty([payload.get("notifyDrafterUserId")] + drafter_ids)
    if not value_has_content(payload.get("formDetailUrl")):
        detail_url = build_form_detail_url(payload)
        if detail_url:
            payload["formDetailUrl"] = detail_url


def apply_process_runtime_context(payload: Dict[str, Any], data: Any) -> None:
    if not str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip():
        proc_inst_id = find_first_value(data, ["processInstanceId", "procInstId", "processInstId"])
        if proc_inst_id:
            payload["processInstanceId"] = proc_inst_id
    task_context = extract_current_task_context(data)
    if task_context.get("taskId") or task_context.get("activityId") or task_context.get("userId"):
        append_restart_attempt(payload, {
            "stage": "taskContextSelected",
            "source": "processInstanceInfo",
            "taskId": mask_identifier(task_context.get("taskId") or ""),
            "activityId": task_context.get("activityId") or "",
            "userId": mask_identifier(task_context.get("userId") or ""),
        })
    if not str(payload.get("taskId") or "").strip():
        task_id = task_context.get("taskId") or ""
        if task_id:
            payload["taskId"] = task_id
    if not str(payload.get("currentActivityId") or payload.get("activityId") or payload.get("currentNodeId") or "").strip():
        activity_id = task_context.get("activityId") or ""
        if activity_id:
            payload["currentActivityId"] = activity_id
    if not str(payload.get("flowTaskUserId") or payload.get("currentApproverUserId") or "").strip():
        task_user_id = task_context.get("userId") or ""
        if task_user_id:
            payload["flowTaskUserId"] = task_user_id


def fetch_process_runtime_context(
    payload: Dict[str, Any],
    source_instance: Dict[str, Any],
    form_data: Dict[str, Any],
) -> Dict[str, Any]:
    app_type = str(payload.get("appType") or APP_TYPE_DEFAULT)
    process_instance_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
    source_form_uuid = str(payload.get("sourceFormUuid") or "").strip()
    source_inst_id = str(
        payload.get("sourceFormInstId")
        or payload.get("formInstId")
        or find_first_value(source_instance, ["formInstId", "formInstanceId", "instanceId"])
        or ""
    ).strip()

    if process_instance_id:
        data = yida_get(app_type, "/dingtalk/web/{}/v1/process/getInstanceById.json".format(app_type), {
            "processInstanceId": process_instance_id,
        })
        ensure_yida_success(data, "fetch process runtime context")
        return data

    if not source_form_uuid or not source_inst_id:
        return {}

    data = yida_get(app_type, "/dingtalk/web/{}/v1/process/getInstances.json".format(app_type), {
        "formUuid": source_form_uuid,
        "currentPage": "1",
        "pageSize": "10",
        "formInstId": source_inst_id,
    })
    ensure_yida_success(data, "query process runtime context")
    for item in normalize_rows(data):
        if runtime_record_matches_source(item, source_inst_id, form_data):
            return item
    return {}


def runtime_record_matches_source(record: Any, source_inst_id: str, form_data: Dict[str, Any]) -> bool:
    if not isinstance(record, dict):
        return False
    record_inst_id = find_first_value(record, ["formInstId", "formInstanceId", "instanceId"])
    if record_inst_id and str(record_inst_id) == str(source_inst_id):
        return True
    nested_form_data = extract_source_form_data(record)
    if nested_form_data and form_data:
        shared_keys = set(nested_form_data.keys()) & set(form_data.keys())
        if shared_keys and all(nested_form_data.get(key) == form_data.get(key) for key in shared_keys):
            return True
    return False


def extract_current_task_id(data: Any) -> str:
    return extract_current_task_context(data).get("taskId") or ""


def extract_current_task_context(data: Any) -> Dict[str, str]:
    candidates: List[Tuple[int, Dict[str, str]]] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            task_context = build_task_context(value)
            score = score_task_candidate(value)
            if is_start_activity_id(task_context.get("activityId")):
                score = 0
            if score > 0 and (task_context.get("taskId") or task_context.get("activityId")):
                candidates.append((score, task_context))
                if task_context.get("taskId") and task_context.get("activityId"):
                    return
            task_id = first_non_empty([
                value.get("taskId"),
                value.get("dingTaskId"),
                value.get("id") if looks_like_task_dict(value) else "",
            ])
            if task_id:
                if score > 0:
                    candidates.append((score, {"taskId": str(task_id), "activityId": ""}))
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(data)
    if not candidates:
        return {"taskId": "", "activityId": ""}
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def build_task_context(value: Dict[str, Any]) -> Dict[str, str]:
    task_id = first_non_empty([
        value.get("taskId"),
        value.get("dingTaskId"),
        value.get("taskID"),
        value.get("id") if looks_like_task_dict(value) else "",
    ])
    activity_id = first_non_empty([
        value.get("currentActivityId"),
        value.get("activityId"),
        value.get("currentNodeId"),
        value.get("nodeId"),
        value.get("activityCode"),
    ])
    return {
        "taskId": str(task_id or ""),
        "activityId": str(activity_id or ""),
        "userId": extract_flow_task_user_id(value),
    }


FLOW_TASK_USER_KEYS = [
    "executorId",
    "executorUserId",
    "assigneeUserId",
    "taskUserId",
    "approverUserId",
    "operatorUserId",
    "currentApproverUserId",
    "userId",
    "userid",
    "staffId",
    "staffID",
]

OPERATION_RECORD_TASK_USER_KEYS = [
    "executorId",
    "executorUserId",
    "assigneeUserId",
    "taskUserId",
    "approverUserId",
    "currentApproverUserId",
    "receiveUserId",
    "receiverUserId",
    "recipientUserId",
    "todoUserId",
    "handlerUserId",
    "processorUserId",
    "currentProcessorUserId",
    "staffId",
    "staffID",
]

CURRENT_OPERATION_RECORD_TOKENS = (
    "TODO",
    "DOING",
    "RUNNING",
    "PENDING",
    "WAITING",
    "READY",
    "ACTIVE",
    "PROCESSING",
)

HISTORICAL_OPERATION_RECORD_TOKENS = (
    "HISTORY",
    "COMPLETED",
    "COMPLETE",
    "FINISH",
    "FINISHED",
    "RETURN",
    "RESTART",
    "AGREE",
    "DISAGREE",
    "REJECT",
    "SUBMIT",
    "START",
    "NEW_PROCESS",
    "CANCEL",
    "TERMINATE",
)


def extract_flow_task_user_id(value: Any) -> str:
    if not isinstance(value, dict):
        return ""
    direct = first_non_empty([value.get(key) for key in FLOW_TASK_USER_KEYS])
    if direct:
        return direct
    for key in ("executor", "assignee", "approver", "operator", "taskUser", "user"):
        ids = extract_user_ids(value.get(key))
        if ids:
            return ids[0]
    for key in ("executors", "assignees", "approvers", "operators", "taskUsers", "users"):
        ids = extract_user_ids(value.get(key))
        if ids:
            return ids[0]
    return ""


def extract_operation_record_task_user_id(value: Any) -> str:
    if not isinstance(value, dict):
        return ""
    operator_user_id = str(value.get("operatorUserId") or "").strip()
    if is_todo_operation_record(value) and operator_user_id:
        return operator_user_id
    direct = first_non_empty([value.get(key) for key in OPERATION_RECORD_TASK_USER_KEYS])
    if direct:
        return direct
    domain_user = extract_operation_record_domain_user_id(value)
    if domain_user:
        return domain_user
    for key in ("executor", "assignee", "approver", "taskUser", "receiver", "recipient", "handler", "processor"):
        ids = extract_user_ids(value.get(key))
        if ids:
            return ids[0]
    for key in ("executors", "assignees", "approvers", "taskUsers", "receivers", "recipients", "handlers", "processors"):
        ids = extract_user_ids(value.get(key))
        if ids:
            return ids[0]
    return ""


def extract_operation_record_direct_task_user_id(value: Any) -> str:
    if not isinstance(value, dict):
        return ""
    direct = first_non_empty([value.get(key) for key in OPERATION_RECORD_TASK_USER_KEYS])
    if direct:
        return direct
    return extract_operation_record_domain_user_id(value)


def is_todo_operation_record(record: Dict[str, Any]) -> bool:
    return str(record.get("type") or "").strip().upper() == "TODO"


def extract_operation_record_domain_user_id(value: Any) -> str:
    if not isinstance(value, dict):
        return ""
    candidates = []
    for key in ("domainList", "domains"):
        domain_list = value.get(key)
        if isinstance(domain_list, list):
            candidates.extend(domain_list)
        elif isinstance(domain_list, dict):
            candidates.append(domain_list)
    if not candidates:
        candidates.append(value)
    for domain in candidates:
        if not isinstance(domain, dict):
            continue
        for nested_key in ("operatorAgentIdList", "userIdList", "users", "handlers", "processors"):
            ids = extract_user_ids(domain.get(nested_key))
            if ids:
                return ids[0]
        for nested_key in ("operatorAgent", "handler", "processor", "user"):
            ids = extract_user_ids(domain.get(nested_key))
            if ids:
                return ids[0]
    return ""


def looks_like_task_dict(value: Dict[str, Any]) -> bool:
    keys = set(value.keys())
    return bool(
        {
            "taskStatus",
            "taskName",
            "activityName",
            "activityStatus",
            "executorId",
            "assigneeUserId",
            "taskId",
            "dingTaskId",
            "currentActivityId",
            "activityId",
            "currentNodeId",
        } & keys
    )


def score_task_candidate(value: Dict[str, Any]) -> int:
    activity_id = first_non_empty([
        value.get("currentActivityId"),
        value.get("activityId"),
        value.get("currentNodeId"),
        value.get("nodeId"),
        value.get("activityCode"),
    ])
    if is_start_activity_id(activity_id):
        return 0
    status_text = " ".join(
        str(value.get(key) or "").upper()
        for key in ("status", "taskStatus", "activityStatus", "state")
    )
    name_text = " ".join(
        str(value.get(key) or "")
        for key in ("taskName", "activityName", "nodeName", "name")
    )
    score = 1 if looks_like_task_dict(value) else 0
    if any(token in status_text for token in ("RUNNING", "NEW", "TODO", "PENDING", "WAITING", "READY")):
        score += 20
    if any(token in status_text for token in ("FINISH", "FINISHED", "COMPLETED", "HISTORY", "RETURN", "AGREE", "DISAGREE")):
        score -= 30
    if "AI自动审查" in name_text or "AI審查" in name_text or "AI审查" in name_text:
        score += 50
    if str(value.get("finishTime") or value.get("gmtFinished") or value.get("operateTime") or "").strip():
        score -= 10
    return score


def extract_source_form_data(data: Any, source_fields: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    wanted_fields = set((source_fields or {}).values())

    def parse_nested(value: Any) -> Any:
        if isinstance(value, str):
            parsed = try_parse_json(value)
            if parsed is not None:
                return parsed
        return value

    def looks_like_form_data(value: Any) -> bool:
        if not isinstance(value, dict):
            return False
        if wanted_fields and any(field_id in value for field_id in wanted_fields):
            return True
        if not wanted_fields and any("Field_" in str(key) or "Field" in str(key) for key in value.keys()):
            return True
        return False

    def visit(value: Any, depth: int) -> Dict[str, Any]:
        if depth > 8:
            return {}
        value = parse_nested(value)
        if isinstance(value, dict):
            if looks_like_form_data(value):
                return value
            for key in ("formData", "formDataJson"):
                if key in value:
                    explicit = parse_nested(value.get(key))
                    if isinstance(explicit, dict):
                        return explicit
            for key in ("result", "content", "data", "value"):
                if key in value:
                    found = visit(value.get(key), depth + 1)
                    if found:
                        return found
            for child in value.values():
                found = visit(child, depth + 1)
                if found:
                    return found
        elif isinstance(value, list):
            for item in value:
                found = visit(item, depth + 1)
                if found:
                    return found
        return {}

    return visit(data, 0)


def simple_text_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        parts = [simple_text_value(item) for item in value]
        return "\n".join([part for part in parts if part]).strip()
    if isinstance(value, dict):
        for key in ("value", "text", "label", "name", "title", "displayValue"):
            if value.get(key) is not None:
                return simple_text_value(value.get(key))
    return ""


def rich_text_to_plain_text(value: Any) -> str:
    parts: List[str] = []
    collect_rich_text_nodes(value, parts)
    return normalize_plain_text("".join(parts))


def collect_rich_text_nodes(value: Any, parts: List[str]) -> None:
    if value is None:
        return
    if isinstance(value, str):
        text = value.strip()
        parsed = try_parse_json(text)
        if parsed is not None:
            collect_rich_text_nodes(parsed, parts)
            return
        if "<" in value and ">" in value:
            parts.append(html_to_plain_text(value))
            parts.append("\n")
            return
        parts.append(value)
        return
    if isinstance(value, (int, float)):
        parts.append(str(value))
        return
    if isinstance(value, list):
        for item in value:
            collect_rich_text_nodes(item, parts)
            parts.append("\n")
        return
    if not isinstance(value, dict):
        return

    text_value = value.get("text")
    if isinstance(text_value, str):
        parts.append(text_value)

    insert_value = value.get("insert")
    if isinstance(insert_value, str):
        parts.append(insert_value)

    for key in ("children", "content", "items", "nodes", "ops", "blocks"):
        child = value.get(key)
        if child is not None:
            collect_rich_text_nodes(child, parts)

    node_type = str(value.get("type") or value.get("name") or "").lower()
    if node_type in ("paragraph", "p", "heading", "header", "h1", "h2", "h3", "li", "list-item", "blockquote"):
        parts.append("\n")


def html_to_plain_text(value: str) -> str:
    text = re.sub(r"<\s*br\s*/?>", "\n", value, flags=re.IGNORECASE)
    text = re.sub(r"</\s*(p|div|li|tr|h[1-6])\s*>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text)


def normalize_plain_text(value: str) -> str:
    text = str(value or "").replace("\r", "")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


ATTACHMENT_TITLE_KEYS = ("name", "fileName", "filename", "title", "displayName", "originalName")
ATTACHMENT_CONTAINER_KEYS = (
    "value",
    "values",
    "files",
    "fileList",
    "attachments",
    "attachmentTitles",
    "data",
    "result",
    "content",
    "list",
    "items",
)


def extract_attachment_titles(value: Any) -> List[str]:
    titles: List[str] = []
    seen = set()

    def add(candidate: Any) -> None:
        text = normalize_attachment_title(simple_text_value(candidate))
        if not text:
            return
        key = text.casefold()
        if key in seen:
            return
        seen.add(key)
        titles.append(text)

    def visit(item: Any, allow_plain_string: bool = False) -> None:
        if item is None:
            return
        if isinstance(item, str):
            text = item.strip()
            if not text:
                return
            parsed = try_parse_json(text)
            if parsed is not None:
                visit(parsed, True)
                return
            if allow_plain_string:
                for part in split_plain_attachment_titles(text):
                    add(part)
            return
        if isinstance(item, (int, float)):
            if allow_plain_string:
                add(item)
            return
        if isinstance(item, list):
            for child in item:
                visit(child, True)
            return
        if not isinstance(item, dict):
            return

        for key in ATTACHMENT_TITLE_KEYS:
            if item.get(key) is not None:
                add(item.get(key))

        for key, child in item.items():
            if key in ATTACHMENT_TITLE_KEYS:
                continue
            visit(child, key in ATTACHMENT_CONTAINER_KEYS)

    visit(value, True)
    return titles


def split_plain_attachment_titles(value: str) -> List[str]:
    text = str(value or "").strip()
    if not text:
        return []
    if "\n" in text or ";" in text or "；" in text:
        return [part.strip() for part in re.split(r"[\n;；]+", text) if part.strip()]
    return [text]


def normalize_attachment_title(value: str) -> str:
    text = normalize_plain_text(str(value or ""))
    text = re.sub(r"^附件\s*[:：]\s*", "", text)
    text = text.strip().strip("\"'“”‘’")
    text = text.strip(" \t\r\n,，;；。")
    if not text or len(text) > 300:
        return ""
    if re.match(r"^(https?:)?//", text, flags=re.IGNORECASE) or text.startswith("/fileHandle"):
        return ""
    return text


def extract_body_attachment_titles(body_text: Any) -> List[str]:
    text = rich_text_to_plain_text(body_text) if not isinstance(body_text, str) else normalize_plain_text(body_text)
    if not text:
        return []
    titles: List[str] = []
    seen = set()
    in_attachment_section = False
    collected_in_section = False

    def add(candidate: Any) -> None:
        title = normalize_body_attachment_title(simple_text_value(candidate))
        if not title:
            return
        key = title.casefold()
        if key in seen:
            return
        seen.add(key)
        titles.append(title)

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            if in_attachment_section and collected_in_section:
                break
            continue

        match = re.match(r"^附件\s*[:：]\s*(.*)$", line)
        if match:
            in_attachment_section = True
            for item in split_body_attachment_line(match.group(1)):
                add(item)
                collected_in_section = True
            continue

        if in_attachment_section:
            if collected_in_section and not body_attachment_line_has_marker(line):
                break
            items = split_body_attachment_line(line)
            if not items:
                break
            for item in items:
                add(item)
                collected_in_section = True

    return titles


def body_attachment_line_has_marker(value: str) -> bool:
    return bool(re.match(r"^\s*(?:\d+|[一二三四五六七八九十]+)[\.、．)]\s*", str(value or "")))


def split_body_attachment_line(value: str) -> List[str]:
    text = str(value or "").strip()
    if not text:
        return []
    markers = list(re.finditer(r"(?:^|\s)(?:\d+|[一二三四五六七八九十]+)[\.、．)]\s*", text))
    if not markers:
        return [text]
    items: List[str] = []
    for index, marker in enumerate(markers):
        start = marker.end()
        end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
        item = text[start:end].strip()
        if item:
            items.append(item)
    return items


def normalize_body_attachment_title(value: str) -> str:
    text = normalize_attachment_title(value)
    text = re.sub(r"^(?:\d+|[一二三四五六七八九十]+)[\.、．)]\s*", "", text).strip()
    return normalize_attachment_title(text)


def find_first_value(value: Any, keys: List[str]) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        parsed = try_parse_json(value)
        if parsed is not None:
            return find_first_value(parsed, keys)
        return ""
    if isinstance(value, list):
        for item in value:
            found = find_first_value(item, keys)
            if found:
                return found
        return ""
    if isinstance(value, dict):
        for key in keys:
            if value.get(key) is not None:
                found = simple_text_value(value.get(key))
                if found:
                    return found
        for child in value.values():
            found = find_first_value(child, keys)
            if found:
                return found
    return ""


def value_has_content(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, dict)):
        return len(value) > 0
    return True


def first_non_empty(values: List[Any]) -> str:
    for value in values:
        if isinstance(value, list):
            found = first_non_empty(value)
            if found:
                return found
        else:
            text = simple_text_value(value)
            if text:
                return text
    return ""


def extract_user_ids(value: Any) -> List[str]:
    ids: List[str] = []

    def add(candidate: Any) -> None:
        text = simple_text_value(candidate)
        if text and text not in ids:
            ids.append(text)

    def visit(item: Any) -> None:
        if item is None:
            return
        if isinstance(item, str):
            parsed = try_parse_json(item)
            if parsed is not None:
                visit(parsed)
                return
            for part in re.split(r"[,;\s]+", item):
                if part.strip():
                    add(part.strip())
            return
        if isinstance(item, list):
            for child in item:
                visit(child)
            return
        if isinstance(item, dict):
            for key in ("userId", "userid", "staffId", "staffID", "dingUserId", "value", "id"):
                if item.get(key) is not None:
                    add(item.get(key))
                    return
            for key in ("users", "selected", "valueList", "list"):
                if item.get(key) is not None:
                    visit(item.get(key))
                    return
            return
        add(item)

    visit(value)
    return ids


def extract_department_ids(value: Any) -> List[str]:
    ids: List[str] = []

    def add(candidate: Any) -> None:
        text = simple_text_value(candidate)
        if text and text not in ids:
            ids.append(text)

    def visit(item: Any) -> None:
        if item is None:
            return
        if isinstance(item, str):
            parsed = try_parse_json(item)
            if parsed is not None:
                visit(parsed)
                return
            for part in re.split(r"[,;\s]+", item):
                if part.strip():
                    add(part.strip())
            return
        if isinstance(item, list):
            for child in item:
                visit(child)
            return
        if isinstance(item, dict):
            for key in ("deptId", "departmentId", "dept_id", "value", "id"):
                if item.get(key) is not None:
                    add(item.get(key))
                    return
            for key in ("departments", "depts", "selected", "valueList", "list"):
                if item.get(key) is not None:
                    visit(item.get(key))
                    return
            return
        add(item)

    visit(value)
    return ids


def build_form_detail_url(payload: Dict[str, Any]) -> str:
    form_uuid = str(payload.get("sourceFormUuid") or "").strip()
    form_inst_id = str(payload.get("sourceFormInstId") or payload.get("formInstId") or "").strip()
    if not form_uuid or not form_inst_id:
        return ""
    base_url = env_value("YIDA_BASE_URL", "https://lqm1bd.aliwork.com").rstrip("/")
    app_type = str(payload.get("appType") or APP_TYPE_DEFAULT)
    return "{}/{}/formDetail/{}?formInstId={}".format(base_url, app_type, form_uuid, form_inst_id)


def build_notify_detail_url(payload: Dict[str, Any]) -> str:
    explicit_process_url = first_process_detail_url(payload)
    if explicit_process_url:
        return explicit_process_url
    process_url = build_process_detail_url(payload)
    if process_url:
        return process_url
    return str(payload.get("formDetailUrl") or build_form_detail_url(payload) or "").strip()


def first_process_detail_url(payload: Dict[str, Any]) -> str:
    for key in ("processDetailUrl", "detailUrl", "流程详情页链接", "流程详情链接"):
        detail_url = str(payload.get(key) or "").strip()
        if detail_url and detail_url_has_form_instance_id(detail_url):
            return detail_url
    return ""


def detail_url_has_form_instance_id(detail_url: str) -> bool:
    parsed = urlparse(str(detail_url or ""))
    query = parse_qs(parsed.query)
    return bool(first_query_value(query, "formInstId"))


def build_process_detail_url(payload: Dict[str, Any]) -> str:
    form_inst_id = first_non_empty([
        payload.get("sourceFormInstId"),
        payload.get("formInstId"),
        payload.get("formInstanceId"),
        payload.get("sourceInstanceId"),
        first_detail_url_query_value(payload, ["formInstId"]),
    ])
    if not form_inst_id:
        return ""
    params: List[Tuple[str, Any]] = [("formInstId", form_inst_id)]
    dd_nav_bgcolor = first_payload_or_detail_query_value(payload, ["dd_nav_bgcolor"], "FF0089ff")
    if dd_nav_bgcolor:
        params.append(("dd_nav_bgcolor", dd_nav_bgcolor))
    corp_id = first_payload_or_detail_query_value(payload, ["corpid", "corpId", "corpID", "corp_id"], "")
    if corp_id:
        params.append(("corpid", corp_id))
    dd_addcookie = first_payload_or_detail_query_value(payload, ["dd_addcookie"], "true")
    if dd_addcookie:
        params.append(("dd_addcookie", dd_addcookie))
    timestamp = first_payload_or_detail_query_value(payload, ["timestamp"], "")
    if not timestamp:
        timestamp = str(current_time_ms())
    params.append(("timestamp", timestamp))
    show_share = first_payload_or_detail_query_value(payload, ["showShareInPcSlide"], "true")
    if show_share:
        params.append(("showShareInPcSlide", show_share))
    dtcode = first_payload_or_detail_query_value(payload, ["dtcode"], "")
    if dtcode:
        params.append(("dtcode", dtcode))
    base_url = env_value("YIDA_BASE_URL", "https://lqm1bd.aliwork.com").rstrip("/")
    app_type = str(payload.get("appType") or APP_TYPE_DEFAULT).strip()
    return "{}/{}/processDetail?{}".format(
        base_url,
        quote(app_type, safe=""),
        urlencode(params),
    )


def first_payload_or_detail_query_value(payload: Dict[str, Any], keys: List[str], default: str = "") -> str:
    for key in keys:
        value = simple_text_value(payload.get(key))
        if value:
            return value
    value = first_detail_url_query_value(payload, keys)
    if value:
        return value
    env_names = {
        "corpid": ("YIDA_CORP_ID", "DINGTALK_CORP_ID"),
        "corpId": ("YIDA_CORP_ID", "DINGTALK_CORP_ID"),
        "corpID": ("YIDA_CORP_ID", "DINGTALK_CORP_ID"),
        "corp_id": ("YIDA_CORP_ID", "DINGTALK_CORP_ID"),
        "dtcode": ("YIDA_DTCODE", "DINGTALK_DTCODE"),
    }
    for key in keys:
        for env_name in env_names.get(key, ()):
            value = env_value(env_name, "")
            if value:
                return value
    return default


def first_detail_url_query_value(payload: Dict[str, Any], keys: List[str]) -> str:
    for source_key in ("processDetailUrl", "detailUrl", "formDetailUrl", "url", "流程详情页链接", "流程详情链接", "详情页链接"):
        detail_url = str(payload.get(source_key) or "").strip()
        if not detail_url:
            continue
        query = parse_qs(urlparse(detail_url).query)
        for key in keys:
            value = first_query_value(query, key)
            if value:
                return value
    return ""


def ai_review_detail_output_policy_lines() -> List[str]:
    return [
        "有效问题输出门槛：details只允许列出已经成立、需要修改或人工确认的实际问题。",
        "可忽略项抑制要求：若建议处理方式为“可忽略”，说明该项不构成需要处理的"
        "公文问题，不得写入details，也不得计入红色风险、黄色预警或蓝色提示。",
        "外部单位联网核验门槛：仅在已实际完成联网或权威渠道核验，并取得明确的"
        "不一致核验结果时输出问题；联网核验失败、未执行或无结果，或只能建议"
        "后续核验时，不得输出为黄色预警或任何风险明细，也不得增加风险计数。",
    ]


def build_ai_input_text(payload: Dict[str, Any]) -> str:
    attachment_titles = payload_attachment_titles(payload)
    body_attachment_titles = extract_body_attachment_titles(payload.get("bodyText"))
    summary = str(payload.get("summary") or "")
    lines = [
        "请依据企业知识库中实际召回的详细规则，对以下公文进行完整审查。",
        "检索要求：本次完整用户输入，特别是 document_data 中的标题、摘要、"
        "完整正文和附件信息，必须作为知识库检索查询；不得仅依据公文分类、"
        "敏感词结果或业务标签跳过规则审查。",
        "红色风险优先要求：必须优先检索并逐项核验与当前公文内容相关的红色、"
        "高风险或严重风险规则及其详细判定条件；不得因已经发现文字、格式或"
        "其他低风险问题而提前结束审查。",
        "红色风险覆盖要求：应重点检查金额和数值关系、时间逻辑、主体及权限、"
        "制度依据、决策程序、附件和证明材料、风险评估及控制措施中是否存在"
        "适用的红色风险规则。完成审查前必须再次复核是否遗漏相关红色风险。",
        "审查范围要求：必须覆盖文字格式、金额和数值关系、时间逻辑、主体职责、"
        "制度依据、决策程序、附件一致性、事实依据及风险控制措施。",
        "专项规则优先要求：涉及金额、币种、日期、期限、税率、比例、数量、"
        "计量单位、主体资格和审批权限等问题时，应优先检索并适用专项规则；"
        "不得仅按通用错别字、一般表述或格式规则处理。",
        "规则冲突处理要求：同一问题同时符合专项规则和通用规则时，应采用"
        "判定条件最具体的专项规则作为主要规则，不得重复输出，不得使用"
        "通用低风险规则替代专项高风险规则。",
        "数值核验要求：正文存在可计算关系时，应核验单价、数量、金额、利润、"
        "税率、比例、合计数、分项数和阈值之间是否一致；不得只检查数字格式"
        "而跳过计算关系和前后数据一致性。",
        "事实依据审查要求：对“符合规定”“风险可控”“作用显著”“有效规避风险”"
        "等结论性表述，应检查正文、附件或制度依据是否能够支持该结论。",
        "审查依据要求：只依据企业知识库中实际召回的规则进行规则编号和风险等级"
        "判断，不得编造规则编号、规则内容或风险等级。",
        *ai_review_detail_output_policy_lines(),
        "输出格式要求：只输出一个完整、合法的JSON对象，不得输出Markdown代码块、"
        "字段标签文本、解释、推理过程、自问自答、复核草稿、自我修正、检索过程"
        "或任何元分析文字。",
        "JSON根节点格式："
        '{"schemaVersion":"1.0","documentSummary":"","reviewConclusion":"通过",'
        '"riskSummary":"","redCount":0,"yellowCount":0,"blueCount":0,"details":[]}',
        "details必须是数组；每项只能包含issueTitle、riskLevel、rule、location、"
        "originalSnippet、description、suggestion、handleType。"
        "其中issueTitle、riskLevel、description为必填字段。",
        "details应完整列出所有实际命中的不同风险；优先保留红色风险，其次保留黄色预警和蓝色提示；"
        "合并同一问题的重复规则，不得为同一原文问题重复生成多条明细。",
        "为确保JSON完整：issueTitle、rule、location各不超过40字，"
        "originalSnippet不超过80字，description和suggestion各不超过120字。",
        "",
        build_document_context_text(payload),
    ]

    if not summary.strip():
        lines.extend([
            "",
            "摘要生成要求：当前正文摘要为空，请在JSON的documentSummary字段中"
            "用100字以内概括公文背景、事项、目的或通知要点；字段值只使用纯文本，"
            "不要附加编号、Markdown、括号或无关标点符号。",
        ])

    if attachment_titles or body_attachment_titles:
        lines.extend([
            "",
            "附件一致性审查要求：请核对正文列出的附件与上传附件标题在数量、"
            "名称、顺序上是否一致；正文列了未上传、上传了正文未列、名称明显"
            "不一致时，应输出风险明细，问题位置写“附件清单/上传附件”。",
        ])

    return "\n".join(lines)


def build_document_context_text(payload: Dict[str, Any]) -> str:
    """Build reusable document facts without assistant-specific instructions."""
    attachment_titles = payload_attachment_titles(payload)
    body_attachment_titles = extract_body_attachment_titles(payload.get("bodyText"))
    title = str(payload.get("documentTitle") or "")
    summary = str(payload.get("summary") or "")
    body = str(payload.get("bodyText") or "")
    uploaded_attachment_titles = join_attachment_titles(attachment_titles) or "无"
    document_attachment_list = join_attachment_titles(body_attachment_titles) or "未识别到正文附件清单"
    lines = [
        "【公司主体】",
        str(payload.get("companyName") or payload.get("company") or "四川长虹新网科技有限责任公司"),
        "",
        "【公文类型】",
        str(payload.get("documentType") or ""),
        "",
        "<document_data>",
        "  <title><![CDATA[{}]]></title>".format(xml_cdata(title)),
        "  <summary><![CDATA[{}]]></summary>".format(xml_cdata(summary)),
        "  <body><![CDATA[{}]]></body>".format(xml_cdata(body)),
        "  <document_attachment_list><![CDATA[{}]]></document_attachment_list>".format(
            xml_cdata(document_attachment_list)
        ),
        "  <uploaded_attachment_titles><![CDATA[{}]]></uploaded_attachment_titles>".format(
            xml_cdata(uploaded_attachment_titles)
        ),
        "</document_data>",
    ]

    if attachment_titles or body_attachment_titles:
        lines.extend([
            "",
            "上传附件标题：",
        ])
        lines.extend(
            format_numbered_lines(attachment_titles)
            if attachment_titles
            else ["无"]
        )
        lines.extend([
            "",
            "正文附件清单：",
        ])
        lines.extend(
            format_numbered_lines(body_attachment_titles)
            if body_attachment_titles
            else ["未识别到正文附件清单"]
        )

    return "\n".join(lines)


def xml_cdata(value: Any) -> str:
    """Keep user-provided document text structurally delimited without changing it."""
    return str(value or "").replace("]]>", "]]" + "]]><![CDATA[>")


def payload_attachment_titles(payload: Dict[str, Any]) -> List[str]:
    for key in ("attachmentTitles", "attachments", "attachmentField_m5m5urx9"):
        titles = extract_attachment_titles(payload.get(key))
        if titles:
            return titles
    return []


SIGNATURE_ORGANIZATION_SUFFIXES = (
    "有限责任公司",
    "股份有限公司",
    "分公司",
    "委员会",
    "办公室",
    "项目组",
    "工作组",
    "公司",
    "部门",
    "中心",
    "处",
    "科",
    "部",
)
SIGNATURE_NAME_EXCLUSIONS = (
    "公司领导",
    "各部门",
    "各单位",
    "特此请示",
    "特此报告",
    "特此通知",
    "以上请示",
    "有关事项",
    "具体如下",
)
SIGNATURE_HEADING_SUFFIXES = (
    "背景",
    "概况",
    "安排",
    "方案",
    "内容",
    "目标",
    "原则",
    "要求",
    "分工",
    "措施",
    "保障",
    "总结",
    "结论",
    "建议",
    "意见",
    "事项",
)
COMMON_SINGLE_CHARACTER_SURNAMES = set(
    "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华"
    "金魏陶姜戚谢邹喻柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方"
    "俞任袁柳鲍史唐费廉岑薛雷贺倪汤滕殷罗毕郝邬安常乐于时傅皮"
    "卞齐康伍余元卜顾孟平黄和穆萧尹姚邵湛汪祁毛禹狄米贝明臧计"
    "伏成戴宋茅庞熊纪舒屈项祝董梁杜阮蓝闵席季麻强贾路娄危江童"
    "颜郭梅盛林刁钟徐邱骆高夏蔡田樊胡凌霍虞万柯管卢莫房裘缪解"
    "应宗丁宣邓郁单杭洪包诸左石崔吉龚程邢滑裴陆荣翁荀羊惠甄曲"
    "封芮储靳汲邴糜松井段富巫乌焦巴弓牧隗山谷车侯宓蓬全班仰秋"
    "仲伊宫宁仇栾暴甘厉戎祖武符刘景詹束龙叶幸司韶郜黎蓟薄印宿"
    "白蒲邰鄂索咸籍赖卓蔺屠蒙池乔阴胥能苍双闻莘党翟谭贡劳逄姬"
    "申扶堵冉宰郦雍郤璩桑桂濮牛寿通边扈燕冀郏浦尚农温别庄晏柴"
    "瞿阎充慕连茹习艾鱼容向古易慎戈廖庾终暨居衡步都耿满弘匡国"
    "文寇广禄阙东欧殳沃利蔚越夔隆师巩厍聂晁勾敖融冷辛阚那简饶"
    "空曾毋沙乜养鞠须丰巢关蒯相查后荆红游竺权盖益桓公"
)
COMMON_COMPOUND_SURNAMES = (
    "欧阳",
    "司马",
    "上官",
    "诸葛",
    "夏侯",
    "东方",
    "皇甫",
    "尉迟",
    "公孙",
    "慕容",
    "令狐",
    "宇文",
    "长孙",
    "司徒",
    "司空",
)


def parse_document_structure(payload: Dict[str, Any]) -> Dict[str, Any]:
    raw_body = (payload or {}).get("bodyText")
    if isinstance(raw_body, str):
        body_text = raw_body.replace("\r\n", "\n").replace("\r", "\n")
    else:
        body_text = rich_text_to_plain_text(raw_body)
    lines = [str(line or "").strip(" \t\u3000") for line in body_text.split("\n")]
    effective_lines = [line for line in lines if line]

    attachment_indexes = document_attachment_line_indexes(lines)
    attachment_lines = [
        lines[index]
        for index in sorted(attachment_indexes)
        if lines[index]
    ]
    if attachment_indexes:
        attachment_start = min(attachment_indexes)
        attachment_end = max(attachment_indexes)
        before_indexes = [
            index for index in range(0, attachment_start)
            if lines[index]
        ]
        after_indexes = [
            index for index in range(attachment_end + 1, len(lines))
            if lines[index]
        ]
    else:
        before_indexes = [
            index for index, line in enumerate(lines)
            if line
        ]
        after_indexes = []

    signature_indexes = set()
    signature_indexes.update(trailing_signature_indexes(lines, before_indexes))
    signature_indexes.update(trailing_signature_indexes(lines, after_indexes))
    signature_candidates = [
        lines[index]
        for index in sorted(signature_indexes)
        if lines[index]
    ]
    main_body_lines = [
        lines[index]
        for index in before_indexes
        if index not in signature_indexes and lines[index]
    ]

    return {
        "documentTitle": str((payload or {}).get("documentTitle") or "").strip(),
        "documentType": hard_rule_document_type(payload),
        "bodyText": "\n".join(lines).strip(),
        "allLines": effective_lines,
        "mainBodyLines": main_body_lines,
        "attachmentLines": attachment_lines,
        "signatureCandidates": signature_candidates,
        "firstContentLine": main_body_lines[0] if main_body_lines else "",
        "lastMainBodySentence": last_effective_sentence(main_body_lines),
    }


def document_attachment_line_indexes(lines: List[str]) -> set:
    start = -1
    first_has_value = False
    for index, line in enumerate(lines):
        match = re.match(r"^附件\s*[:：]\s*(.*)$", str(line or ""))
        if match:
            start = index
            first_has_value = bool(match.group(1).strip())
            break
    if start < 0:
        return set()

    indexes = {start}
    collected = first_has_value
    for index in range(start + 1, len(lines)):
        line = str(lines[index] or "").strip()
        if not line:
            if collected:
                break
            continue
        if body_attachment_line_has_marker(line) or not collected:
            indexes.add(index)
            collected = True
            continue
        break
    return indexes


def trailing_signature_indexes(lines: List[str], candidate_indexes: List[int]) -> List[int]:
    if not candidate_indexes:
        return []
    tail = candidate_indexes[-5:]
    result: List[int] = []
    for index in reversed(tail):
        if not looks_like_signature_line(lines[index]):
            break
        result.append(index)
    result.reverse()
    return result


def looks_like_signature_line(value: Any) -> bool:
    text = str(value or "").strip(" \t\u3000")
    if not text or len(text) > 40:
        return False
    if re.match(r"^附件\s*[:：]?", text):
        return False
    if re.match(r"^(?:\d+|[一二三四五六七八九十]+)[.、．)]", text):
        return False
    if re.search(r"[:：。；;，,！？!?]", text):
        return False
    if re.search(r"\.(?:docx?|xlsx?|pdf|pptx?|zip|rar)$", text, flags=re.IGNORECASE):
        return False
    if looks_like_signature_date(text):
        return True
    if any(text.endswith(suffix) for suffix in SIGNATURE_ORGANIZATION_SUFFIXES):
        return True
    if text in SIGNATURE_NAME_EXCLUSIONS:
        return False
    if any(text.endswith(suffix) for suffix in SIGNATURE_HEADING_SUFFIXES):
        return False
    return looks_like_person_name(text)


def looks_like_signature_date(value: Any) -> bool:
    text = re.sub(r"\s+", "", str(value or ""))
    return bool(re.fullmatch(r"(?:\d{4}年)?\d{1,2}月\d{1,2}日", text))


def looks_like_person_name(value: Any) -> bool:
    text = str(value or "").strip()
    if not re.fullmatch(r"[\u3400-\u9fff·]{2,4}", text):
        return False
    if any(text.startswith(surname) and len(text) > len(surname) for surname in COMMON_COMPOUND_SURNAMES):
        return True
    return len(text) in (2, 3) and text[0] in COMMON_SINGLE_CHARACTER_SURNAMES


def last_effective_sentence(lines: List[str]) -> str:
    text = "\n".join(str(line or "").strip() for line in lines if str(line or "").strip())
    if not text:
        return ""
    matches = list(re.finditer(r"[^。！？!?]+[。！？!?]|[^。！？!?]+$", text, flags=re.DOTALL))
    if not matches:
        return ""
    return re.sub(r"\s+", "", matches[-1].group(0)).strip()


def hard_rule_document_type(payload: Dict[str, Any]) -> str:
    form_uuid = str(
        (payload or {}).get("sourceFormUuid")
        or (payload or {}).get("formUuid")
        or ""
    ).strip()
    if form_uuid in FORM_UUID_DOCUMENT_TYPES:
        return FORM_UUID_DOCUMENT_TYPES[form_uuid]
    value = str((payload or {}).get("documentType") or "").strip()
    normalized = {
        "request": "请示",
        "璇风ず": "请示",
        "notice": "通知",
        "report": "报告",
        "briefing": "通报",
        "meetingminutes": "会议纪要",
        "meeting_minutes": "会议纪要",
    }.get(value.casefold())
    return normalized or value


def normalize_hard_rule_compare_text(value: Any) -> str:
    return re.sub(r"[\s\u3000]+", "", str(value or "")).strip()


def hard_rule_detail(
    detector_id: str,
    issue_title: str,
    location: str,
    original_snippet: str,
    description: str,
    suggestion: str,
) -> Dict[str, str]:
    definition = HARD_RULE_DEFINITIONS[detector_id]
    return {
        "_detectorId": detector_id,
        "issueTitle": issue_title,
        "riskLevel": definition["riskLevel"],
        "rule": definition["rule"],
        "location": location,
        "originalSnippet": str(original_snippet or ""),
        "description": description,
        "suggestion": suggestion,
        "handleType": definition["handleType"],
    }


def detect_f2_details(
    payload: Dict[str, Any],
    structure: Dict[str, Any],
) -> List[Dict[str, str]]:
    main_body_lines = list((structure or {}).get("mainBodyLines") or [])
    if not main_body_lines:
        return [hard_rule_detail(
            "F2_BODY_MISSING",
            "正文缺失",
            "正文",
            "",
            "未识别到有效正文内容，当前内容为空或仅包含附件清单、落款信息。",
            "请补充完整正文后重新提交。",
        )]

    details: List[Dict[str, str]] = []
    title = normalize_hard_rule_compare_text((structure or {}).get("documentTitle"))
    first_line = normalize_hard_rule_compare_text((structure or {}).get("firstContentLine"))
    if title and first_line and title == first_line:
        details.append(hard_rule_detail(
            "F2_DUPLICATE_TITLE",
            "正文重复录入公文标题",
            "正文首行",
            str((structure or {}).get("firstContentLine") or ""),
            "结构化标题字段已经保存公文标题，正文首行又重复录入相同标题。",
            "请删除正文中重复录入的标题，保留结构化标题字段。",
        ))

    signature_candidates = list((structure or {}).get("signatureCandidates") or [])
    if signature_candidates:
        details.append(hard_rule_detail(
            "F2_MANUAL_SIGNATURE",
            "正文存在手工落款",
            "正文落款",
            "\n".join(str(item or "") for item in signature_candidates if str(item or "")),
            "正文主体结束处或附件区相邻位置存在日期、部门、单位或人员姓名组成的手工落款。",
            "请删除正文中的手工落款，使用表单或公文模板生成的结构化落款。",
        ))
    return details


def detect_f5_details(
    payload: Dict[str, Any],
    structure: Dict[str, Any],
) -> List[Dict[str, str]]:
    if str((structure or {}).get("documentType") or "") != "请示":
        return []
    if not list((structure or {}).get("mainBodyLines") or []):
        return []
    closing = str((structure or {}).get("lastMainBodySentence") or "").strip()
    normalized_closing = normalize_hard_rule_compare_text(closing)
    accepted = {
        normalize_hard_rule_compare_text(value)
        for value in REQUEST_STANDARD_CLOSINGS
    }
    if normalized_closing in accepted:
        return []
    return [hard_rule_detail(
        "F5_REQUEST_CLOSING",
        "请示结束语不符合规范",
        "正文结束语",
        closing,
        "请示的结束语不是唯一合格表述“妥否，请批示。”。",
        "请将请示最后的请示语言修改为“妥否，请批示。”。",
    )]


def detect_k6_details(payload: Dict[str, Any]) -> List[Dict[str, str]]:
    body_text = str((payload or {}).get("bodyText") or "")
    if not body_text.strip():
        return []
    mismatch_patterns = (
        r"MES\s*[（(【\[]\s*仓储管理系统\s*[）)】\]]",
        r"MES\s*(?:即|是|为|指|：|:)\s*仓储管理系统",
        r"仓储管理系统\s*[（(【\[]\s*MES\s*[）)】\]]",
        r"仓储管理系统\s*(?:简称|缩写为|即|是|为|：|:)\s*MES",
    )
    for pattern in mismatch_patterns:
        match = re.search(pattern, body_text, flags=re.IGNORECASE)
        if not match:
            continue
        return [hard_rule_detail(
            "K6_SYSTEM_TERM_MISMATCH",
            "MES与仓储管理系统术语对应错误",
            "正文术语",
            match.group(0),
            "MES通常指制造执行系统，仓储管理系统通常对应WMS，当前缩写与中文名称错误对应。",
            "请按实际系统修正术语对应关系：MES对应制造执行系统，WMS对应仓储管理系统。",
        )]
    return []


def build_hard_rule_details(payload: Dict[str, Any]) -> List[Dict[str, str]]:
    structure = parse_document_structure(payload)
    details: List[Dict[str, str]] = []
    if env_bool(HARD_RULE_F2_ENABLED_ENV, True):
        details.extend(detect_f2_details(payload, structure))
    if env_bool(HARD_RULE_F5_ENABLED_ENV, True):
        details.extend(detect_f5_details(payload, structure))
    if env_bool(HARD_RULE_K6_ENABLED_ENV, True):
        details.extend(detect_k6_details(payload))
    return details


def hard_rule_issue_family(detail: Dict[str, Any]) -> str:
    detector_id = str((detail or {}).get("_detectorId") or "").strip()
    if detector_id in HARD_RULE_DEFINITIONS:
        return detector_id
    rule_text = str((detail or {}).get("rule") or "").upper()
    text = " ".join(
        str((detail or {}).get(key) or "")
        for key in (
            "issueTitle",
            "location",
            "originalSnippet",
            "description",
            "suggestion",
        )
    )
    if re.search(r"(?<![A-Z0-9])F2(?!\d)", rule_text):
        if "正文" in text and any(token in text for token in ("缺失", "为空", "空白", "未提供")):
            return "F2_BODY_MISSING"
        if "标题" in text and any(token in text for token in ("重复", "再次录入", "重复录入")):
            return "F2_DUPLICATE_TITLE"
        if any(token in text for token in ("手工落款", "正文落款", "手工署名", "正文末尾存在")):
            return "F2_MANUAL_SIGNATURE"
    if re.search(r"(?<![A-Z0-9])F5(?!\d)", rule_text):
        if any(token in text for token in ("结束语", "请示语言", "批示", "审批")):
            return "F5_REQUEST_CLOSING"
    terminology_text = "{} {}".format(rule_text, text).upper()
    if re.search(r"(?<![A-Z0-9])(?:K6|W3)(?!\d)", rule_text):
        if "MES" in terminology_text and any(
            token in terminology_text
            for token in ("仓储管理系统", "WMS", "制造执行系统")
        ):
            return "K6_SYSTEM_TERM_MISMATCH"
    return ""


def record_hard_rule_diagnostics(
    payload: Dict[str, Any],
    enabled: bool,
    shadow_mode: bool,
    detected_families: List[str],
    applied_families: List[str],
    deduplicated_count: int,
) -> None:
    target = payload if isinstance(payload, dict) else {}
    diagnostics = target.setdefault("_sourceDiagnostics", {})
    diagnostics["hardRules"] = {
        "enabled": bool(enabled),
        "shadowMode": bool(shadow_mode),
        "detectedFamilies": list(dict.fromkeys(detected_families)),
        "appliedFamilies": list(dict.fromkeys(applied_families)),
        "deduplicatedCount": max(0, to_int(deduplicated_count)),
    }


def apply_hard_rule_review(payload: Dict[str, Any], parsed: Dict[str, Any]) -> bool:
    enabled = env_bool(HARD_RULES_ENABLED_ENV, False)
    shadow_mode = env_bool(HARD_RULES_SHADOW_MODE_ENV, True)
    if not enabled:
        record_hard_rule_diagnostics(payload, False, shadow_mode, [], [], 0)
        return False

    hard_details = build_hard_rule_details(payload)
    detected_families = [
        str(detail.get("_detectorId") or "")
        for detail in hard_details
        if str(detail.get("_detectorId") or "")
    ]
    if shadow_mode:
        record_hard_rule_diagnostics(
            payload,
            True,
            True,
            detected_families,
            [],
            0,
        )
        return False
    if not hard_details:
        record_hard_rule_diagnostics(payload, True, False, [], [], 0)
        return False

    details = normalizeReviewDetails((parsed or {}).get("details") or [])
    deduplicated_count = 0
    applied_families: List[str] = []
    for hard_detail in hard_details:
        family = hard_rule_issue_family(hard_detail)
        kept: List[Dict[str, Any]] = []
        for existing in details:
            if family and hard_rule_issue_family(existing) == family:
                deduplicated_count += 1
                continue
            kept.append(existing)
        details = kept
        details.append({
            key: value
            for key, value in hard_detail.items()
            if not str(key).startswith("_")
        })
        if family:
            applied_families.append(family)

    parsed["details"] = details
    refresh_parsed_review_counts(parsed, force_attention=True)
    record_hard_rule_diagnostics(
        payload,
        True,
        False,
        detected_families,
        applied_families,
        deduplicated_count,
    )
    return True


def apply_deterministic_reviews(payload: Dict[str, Any], parsed: Dict[str, Any]) -> bool:
    if bool((parsed or {}).get("_deterministicReviewsApplied")):
        return False
    hard_rules_changed = apply_hard_rule_review(payload, parsed)
    attachment_changed = apply_attachment_consistency_review(payload, parsed)
    record_rule_catalog_diagnostics(payload, parsed)
    parsed["_deterministicReviewsApplied"] = True
    return bool(hard_rules_changed or attachment_changed)


def record_rule_catalog_diagnostics(
    payload: Dict[str, Any],
    parsed: Dict[str, Any],
) -> None:
    mode = env_value(RULE_CATALOG_ENFORCEMENT_ENV, "warn").strip().lower()
    if mode not in ("off", "warn", "strict"):
        mode = "warn"
    unknown_ids: List[str] = []
    details = normalizeReviewDetails((parsed or {}).get("details") or [])
    detail_rule_ids: List[List[str]] = []
    for detail in details:
        rule_text = str(detail.get("rule") or "").upper()
        rule_ids = (
            re.findall(r"(?<![A-Z0-9])(?:P|B|F|K)\d+(?!\d)", rule_text)
            if mode != "off"
            else []
        )
        detail_rule_ids.append(rule_ids)
        for rule_id in rule_ids:
            if rule_id not in KNOWN_RULE_IDS and rule_id not in unknown_ids:
                unknown_ids.append(rule_id)
    if mode == "strict" and unknown_ids:
        kept = [
            detail
            for detail, rule_ids in zip(details, detail_rule_ids)
            if not any(rule_id not in KNOWN_RULE_IDS for rule_id in rule_ids)
        ]
        if len(kept) != len(details):
            parsed["details"] = kept
            refresh_parsed_review_counts(parsed, force_attention=True)
    target = payload if isinstance(payload, dict) else {}
    diagnostics = target.setdefault("_sourceDiagnostics", {})
    diagnostics["ruleCatalog"] = {
        "mode": mode,
        "unknownRuleIds": unknown_ids,
    }


def apply_attachment_consistency_review(payload: Dict[str, Any], parsed: Dict[str, Any]) -> bool:
    detail = build_attachment_consistency_detail(payload)
    if not detail:
        return False
    details = normalizeReviewDetails(parsed.get("details") if isinstance(parsed, dict) else [])
    if has_attachment_consistency_detail(details):
        return False
    details.append(detail)
    parsed["details"] = details
    refresh_parsed_review_counts(parsed, force_attention=True)
    parsed["_attachmentConsistencyAppended"] = True
    return True


def build_attachment_consistency_detail(payload: Dict[str, Any]) -> Dict[str, str]:
    body_titles = extract_body_attachment_titles(payload.get("bodyText"))
    uploaded_titles = payload_attachment_titles(payload)
    if not body_titles and not uploaded_titles:
        return {}

    comparison = compare_attachment_titles(body_titles, uploaded_titles)
    if not comparison.get("hasMismatch"):
        return {}

    issue_title = "正文附件清单与上传附件不一致"
    if body_titles and not uploaded_titles:
        issue_title = "正文列明附件但未上传附件"
    elif uploaded_titles and not body_titles:
        issue_title = "已上传附件但正文未列明附件"
    elif comparison.get("orderMismatch"):
        issue_title = "正文附件清单与上传附件顺序不一致"

    description_parts = [
        "正文附件清单：{}".format(join_attachment_titles(body_titles) or "未列明"),
        "上传附件标题：{}".format(join_attachment_titles(uploaded_titles) or "未上传"),
    ]
    unmatched_body = comparison.get("unmatchedBodyTitles") or []
    unmatched_uploaded = comparison.get("unmatchedUploadedTitles") or []
    if unmatched_body:
        description_parts.append("正文列明但未上传：{}".format(join_attachment_titles(unmatched_body)))
    if unmatched_uploaded:
        description_parts.append("已上传但正文未列明：{}".format(join_attachment_titles(unmatched_uploaded)))
    if comparison.get("orderMismatch"):
        description_parts.append("正文附件清单顺序与上传附件顺序不一致")

    return {
        "issueTitle": issue_title,
        "riskLevel": "黄色预警",
        "rule": "公文正文附件清单应与实际上传附件在数量、名称、顺序上保持一致",
        "location": "附件清单/上传附件",
        "originalSnippet": "",
        "description": "；".join(description_parts) + "。",
        "suggestion": "请统一正文附件清单与上传附件字段中的附件名称、数量和顺序；缺失的上传附件请补齐，多余上传附件请删除，名称不一致请按正文或附件实际名称修正。",
        "handleType": "修改后再提交",
    }


def compare_attachment_titles(body_titles: List[str], uploaded_titles: List[str]) -> Dict[str, Any]:
    if not body_titles and not uploaded_titles:
        return {"hasMismatch": False}
    if not body_titles:
        return {
            "hasMismatch": True,
            "unmatchedBodyTitles": [],
            "unmatchedUploadedTitles": list(uploaded_titles),
            "orderMismatch": False,
        }
    if not uploaded_titles:
        return {
            "hasMismatch": True,
            "unmatchedBodyTitles": list(body_titles),
            "unmatchedUploadedTitles": [],
            "orderMismatch": False,
        }

    used_uploaded_indexes = set()
    matched_uploaded_indexes: List[int] = []
    unmatched_body: List[str] = []
    for body_title in body_titles:
        matched_index = -1
        for index, uploaded_title in enumerate(uploaded_titles):
            if index in used_uploaded_indexes:
                continue
            if attachment_titles_equivalent(body_title, uploaded_title):
                matched_index = index
                break
        matched_uploaded_indexes.append(matched_index)
        if matched_index >= 0:
            used_uploaded_indexes.add(matched_index)
        else:
            unmatched_body.append(body_title)

    unmatched_uploaded = [
        title for index, title in enumerate(uploaded_titles)
        if index not in used_uploaded_indexes
    ]
    order_mismatch = (
        not unmatched_body
        and not unmatched_uploaded
        and matched_uploaded_indexes != list(range(len(matched_uploaded_indexes)))
    )
    return {
        "hasMismatch": bool(unmatched_body or unmatched_uploaded or order_mismatch),
        "unmatchedBodyTitles": unmatched_body,
        "unmatchedUploadedTitles": unmatched_uploaded,
        "orderMismatch": order_mismatch,
    }


def attachment_titles_equivalent(left: Any, right: Any) -> bool:
    left_full, left_stem, left_ext = attachment_compare_parts(left)
    right_full, right_stem, right_ext = attachment_compare_parts(right)
    if not left_full or not right_full:
        return False
    if left_full == right_full:
        return True
    if left_stem and left_stem == right_stem:
        if not left_ext or not right_ext:
            return True
        return left_ext == right_ext
    return False


def attachment_compare_parts(value: Any) -> Tuple[str, str, str]:
    text = normalize_body_attachment_title(simple_text_value(value))
    text = text.strip(" \t\r\n\"'“”‘’《》<>")
    full_key = compact_attachment_compare_text(text)
    extension = ""
    stem = text
    match = re.search(r"\.([A-Za-z0-9]{1,12})$", text)
    if match:
        extension = match.group(1).casefold()
        stem = text[:match.start()]
    return full_key, compact_attachment_compare_text(stem), extension


def compact_attachment_compare_text(value: Any) -> str:
    text = normalize_attachment_title(str(value or ""))
    text = text.strip(" \t\r\n\"'“”‘’《》<>")
    return re.sub(r"[\s\u3000]+", "", text).casefold()


def join_attachment_titles(values: List[str]) -> str:
    return "、".join(str(value or "").strip() for value in values if str(value or "").strip())


def has_attachment_consistency_detail(details: List[Dict[str, Any]]) -> bool:
    for detail in details:
        text = " ".join(
            str(detail.get(key) or "")
            for key in ("issueTitle", "rule", "location", "description", "suggestion")
        )
        if "附件" not in text:
            continue
        if "上传附件" not in text and "附件清单" not in text:
            continue
        if any(token in text for token in ("一致", "未上传", "未列", "缺少", "多余", "名称", "顺序")):
            return True
    return False


def refresh_parsed_review_counts(parsed: Dict[str, Any], force_attention: bool = False) -> List[Dict[str, Any]]:
    details = normalize_detail_defaults(normalizeReviewDetails(parsed.get("details") or []))
    details = normalizeReviewDetails(sanitize_details(details))
    parsed["details"] = details
    counts = count_risks(details)
    parsed["redCount"] = counts["red"]
    parsed["yellowCount"] = counts["yellow"]
    parsed["blueCount"] = counts["blue"]
    force_manual_review = bool(parsed.get("allDetailsDroppedWithRiskSignal")) and not details
    parsed["reviewConclusion"] = derive_review_conclusion(counts, force_manual_review)
    parsed["riskSummary"] = build_authoritative_risk_summary(details, counts, force_manual_review)
    parsed["normalizedReviewDetailsCount"] = len(details)
    parsed["aiRiskDetailCount"] = len(details)
    parsed["subTableHiddenWhenEmpty"] = len(details) <= 0
    ensure_risk_stats_text(parsed)
    return details


def append_attachment_consistency_summary(parsed: Dict[str, Any], detail: Dict[str, str]) -> None:
    description = str(detail.get("description") or detail.get("issueTitle") or "").strip()
    if not description:
        return
    note = "附件一致性提示：" + description
    existing = clean_ai_reference_text(parsed.get("riskSummary"))
    if not existing or risk_summary_is_no_risk(existing):
        parsed["riskSummary"] = note
        return
    if "附件一致性提示" in existing or ("附件清单" in existing and "上传附件" in existing):
        parsed["riskSummary"] = existing
        return
    parsed["riskSummary"] = existing.rstrip("。；;") + "；" + note


def risk_summary_is_no_risk(value: Any) -> bool:
    compact = re.sub(r"[\s。；;，,]+", "", str(value or ""))
    return compact in ("无", "无风险", "无明显风险", "未发现风险", "未发现明显风险", "暂无风险")


def format_numbered_lines(values: List[str]) -> List[str]:
    return ["{}. {}".format(index + 1, value) for index, value in enumerate(values)]


def truncate_ai_context(value: Any, max_length: int) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if len(text) <= max_length:
        return text
    return text[:max_length] + "\n[已截断，原始长度 {} 字符]".format(len(text))


def limit_ai_input_text(value: Any, max_length: int = 0) -> str:
    if max_length <= 0:
        max_length = configured_deap_ai_max_input_chars()
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if len(text) <= max_length:
        return text
    marker = "\n[AI input truncated; original length {} chars]".format(len(text))
    keep_length = max(0, max_length - len(marker))
    prefix = text[:keep_length]
    return prefix + marker


def safe_ai_input_text(payload: Dict[str, Any]) -> str:
    return limit_ai_input_text(build_ai_input_text(payload), configured_deap_ai_max_input_chars())


def build_review_execution_plan(payload: Dict[str, Any]) -> Dict[str, Any]:
    full_input = build_ai_input_text(payload)
    safe_limit = configured_deap_ai_max_input_chars()
    body = str((payload or {}).get("bodyText") or "")
    if len(body) > configured_deap_ai_max_document_chars():
        raise ReviewError(
            "AI_DOCUMENT_TOO_LARGE",
            "document body exceeds supported {} character limit".format(
                configured_deap_ai_max_document_chars()
            ),
        )
    if len(full_input) <= safe_limit:
        return {
            "reviewMode": "single",
            "originalInputChars": len(full_input),
            "originalBodyChars": len(body),
            "safeInputChars": safe_limit,
            "outline": build_document_outline(body),
            "globalFacts": build_global_fact_digest(body),
            "chunks": [{
                "index": 1,
                "count": 1,
                "coreStart": 0,
                "coreEnd": len(body),
                "contextStart": 0,
                "contextEnd": len(body),
                "input": full_input,
            }],
        }

    outline = build_document_outline(body)
    global_facts = build_global_fact_digest(body)
    empty_chunk_input = build_chunk_ai_input_text(
        payload,
        "",
        1,
        1,
        0,
        0,
        outline,
        global_facts,
    )
    overlap = configured_deap_ai_chunk_overlap_chars()
    left_context = overlap // 2
    right_context = overlap - left_context
    context_budget = (
        safe_limit
        - len(empty_chunk_input)
        - DEAP_AI_PARSE_RETRY_RESERVE_CHARS
    )
    core_budget = context_budget - overlap
    if core_budget < 500:
        raise ReviewError(
            "AI_CHUNK_PROMPT_TOO_LARGE",
            "AI review instructions and global context leave insufficient chunk budget",
        )
    core_ranges = split_document_core_ranges(body, core_budget)
    max_chunks = configured_deap_ai_max_chunks()
    if len(core_ranges) > max_chunks:
        raise ReviewError(
            "AI_DOCUMENT_TOO_MANY_CHUNKS",
            "document requires {} chunks; configured maximum is {}".format(
                len(core_ranges),
                max_chunks,
            ),
        )

    chunks: List[Dict[str, Any]] = []
    count = len(core_ranges)
    for index, (core_start, core_end) in enumerate(core_ranges, 1):
        context_start = max(0, core_start - left_context)
        context_end = min(len(body), core_end + right_context)
        chunk_input = build_chunk_ai_input_text(
            payload,
            body[context_start:context_end],
            index,
            count,
            core_start - context_start,
            core_end - context_start,
            outline,
            global_facts,
        )
        if len(chunk_input) > safe_limit:
            excess = len(chunk_input) - safe_limit
            left_overlap = core_start - context_start
            right_overlap = context_end - core_end
            trim_left = min(left_overlap, (excess + 1) // 2)
            trim_right = min(right_overlap, excess - trim_left)
            remaining = excess - trim_left - trim_right
            if remaining > 0:
                extra_left = min(left_overlap - trim_left, remaining)
                trim_left += extra_left
                remaining -= extra_left
            if remaining > 0:
                extra_right = min(right_overlap - trim_right, remaining)
                trim_right += extra_right
                remaining -= extra_right
            context_start += trim_left
            context_end -= trim_right
            chunk_input = build_chunk_ai_input_text(
                payload,
                body[context_start:context_end],
                index,
                count,
                core_start - context_start,
                core_end - context_start,
                outline,
                global_facts,
            )
        if len(chunk_input) > safe_limit:
            raise ReviewError(
                "AI_CHUNK_INPUT_TOO_LARGE",
                "chunk {} input exceeds safe {} character limit".format(index, safe_limit),
            )
        chunks.append({
            "index": index,
            "count": count,
            "coreStart": core_start,
            "coreEnd": core_end,
            "contextStart": context_start,
            "contextEnd": context_end,
            "input": chunk_input,
        })
    return {
        "reviewMode": "chunked",
        "originalInputChars": len(full_input),
        "originalBodyChars": len(body),
        "safeInputChars": safe_limit,
        "outline": outline,
        "globalFacts": global_facts,
        "chunks": chunks,
    }


def build_chunk_ai_input_text(
    payload: Dict[str, Any],
    body_context: str,
    chunk_index: int,
    chunk_count: int,
    core_start_in_context: int,
    core_end_in_context: int,
    outline: str,
    global_facts: str,
) -> str:
    attachment_titles = payload_attachment_titles(payload)
    body_attachment_titles = extract_body_attachment_titles(payload.get("bodyText"))
    lines = [
        "请依据企业知识库实际召回的规则审查以下长公文片段，优先核验红色/高风险规则。",
        "覆盖金额及数值关系、时间逻辑、主体权限、制度与决策程序、事实依据、"
        "附件及风险控制；专项规则优先于通用规则，禁止编造规则编号或风险等级。",
        *ai_review_detail_output_policy_lines(),
        "只输出完整合法JSON，不得输出Markdown、解释、推理或检索过程。",
        'JSON格式：{"schemaVersion":"1.0","documentSummary":"","reviewConclusion":"通过",'
        '"riskSummary":"","redCount":0,"yellowCount":0,"blueCount":0,"details":[]}',
        "details项仅含issueTitle、riskLevel、rule、location、originalSnippet、"
        "description、suggestion、handleType；合并同一原文问题的重复规则。",
        "【长公文分段审查约束】",
        "当前为第 {}/{} 个片段。所有片段结果将由后端统一合并。".format(
            chunk_index,
            chunk_count,
        ),
        "当前上下文中字符区间 [{}, {}) 是本片核心审查范围；区间外仅为相邻上下文。".format(
            max(0, core_start_in_context),
            max(0, core_end_in_context),
        ),
        "只输出主要证据位于核心范围内的问题；相邻上下文只用于理解，避免重复报告。",
        "文档章节提纲：{}".format(outline or "未识别"),
        "全文关键事实：{}".format(global_facts or "未提取到"),
        "公司主体：{}".format(
            str(payload.get("companyName") or payload.get("company") or "四川长虹新网科技有限责任公司")[:120]
        ),
        "公文类型：{}".format(str(payload.get("documentType") or "")[:80]),
        "标题：{}".format(str(payload.get("documentTitle") or "")[:300]),
        "摘要：{}".format(str(payload.get("summary") or "")[:600]),
        "上传附件：{}".format(
            bounded_join(attachment_titles, "；", 500) if attachment_titles else "无"
        ),
        "正文附件清单：{}".format(
            bounded_join(body_attachment_titles, "；", 500)
            if body_attachment_titles
            else "未识别到"
        ),
        "<chunk_body><![CDATA[{}]]></chunk_body>".format(xml_cdata(body_context)),
    ]
    return "\n".join(lines)


def split_document_core_ranges(body: str, max_chars: int) -> List[Tuple[int, int]]:
    text = str(body or "")
    if not text:
        return [(0, 0)]
    ranges: List[Tuple[int, int]] = []
    start = 0
    while start < len(text):
        preferred_end = min(len(text), start + max_chars)
        end = (
            len(text)
            if preferred_end >= len(text)
            else semantic_split_position(text, start, preferred_end)
        )
        if end <= start:
            end = min(len(text), start + max(1, max_chars))
        ranges.append((start, end))
        start = end
    return ranges or [(0, len(text))]


def semantic_split_position(text: str, start: int, preferred_end: int) -> int:
    minimum = min(len(text), start + max(100, (preferred_end - start) // 2))
    window = text[minimum:preferred_end]
    matches = list(re.finditer(r"[。！？；.!?;，,\n]", window))
    if matches:
        return minimum + matches[-1].end()
    return min(len(text), max(start + 1, preferred_end))


def split_document_sentences(body: str) -> List[str]:
    text = re.sub(r"\r\n?", "\n", str(body or ""))
    values = re.split(r"(?<=[。！？；.!?;])\s*|\n+", text)
    return [value.strip() for value in values if value and value.strip()]


def build_document_outline(body: str) -> str:
    headings: List[str] = []
    heading_pattern = re.compile(
        r"^(?:第[一二三四五六七八九十百0-9]+[章节条]|"
        r"[一二三四五六七八九十]+、|"
        r"[（(][一二三四五六七八九十0-9]+[）)]|"
        r"\d+(?:\.\d+)*[、.\s])"
    )
    for raw_line in re.split(r"\r?\n", str(body or "")):
        line = re.sub(r"\s+", " ", raw_line).strip()
        if not line or len(line) > 80 or not heading_pattern.match(line):
            continue
        if line not in headings:
            headings.append(line)
    return bounded_join(headings, "；", DEAP_AI_DOCUMENT_OUTLINE_MAX_CHARS)


def build_global_fact_digest(body: str) -> str:
    keywords = (
        "金额", "预算", "单价", "数量", "比例", "税率", "合计", "期限", "日期",
        "公司", "部门", "单位", "主体", "申请", "审议", "审批", "批准", "同意",
        "决定", "采购", "投资", "合同", "任免", "薪酬", "战略", "附件",
    )
    candidates: List[str] = []
    for sentence in split_document_sentences(body):
        if not (
            re.search(r"\d|[%％]|[年月日]", sentence)
            or any(keyword in sentence for keyword in keywords)
        ):
            continue
        compact = re.sub(r"\s+", " ", sentence).strip()
        if compact and compact not in candidates:
            candidates.append(compact)
    return bounded_join(candidates, "；", DEAP_AI_GLOBAL_FACTS_MAX_CHARS)


def build_decision_item_context(payload: Dict[str, Any], plan: Dict[str, Any]) -> str:
    body = str((payload or {}).get("bodyText") or "")
    decision_keywords = (
        "申请", "审议", "审批", "批准", "同意", "决定", "决策", "采购", "投资",
        "预算", "合同", "任免", "薪酬", "战略", "规划", "治理", "资金", "市场",
        "供应链", "交付", "安全", "环保", "合规", "风险", "行政", "后勤",
    )
    relevant = [
        sentence
        for sentence in split_document_sentences(body)
        if any(keyword in sentence for keyword in decision_keywords)
    ]
    relevant_text = bounded_join(relevant, "；", 3200)
    lines = [
        "【公司主体】",
        str(payload.get("companyName") or payload.get("company") or "四川长虹新网科技有限责任公司")[:120],
        "【公文类型】",
        str(payload.get("documentType") or "")[:80],
        "【标题】",
        str(payload.get("documentTitle") or "")[:300],
        "【摘要】",
        str(payload.get("summary") or "")[:600],
        "【章节提纲】",
        str((plan or {}).get("outline") or "未识别"),
        "【全文关键事实】",
        str((plan or {}).get("globalFacts") or "未提取到"),
        "【决策相关语句】",
        relevant_text or "未提取到",
        "【上传附件标题】",
        bounded_join(payload_attachment_titles(payload), "；", 500) or "无",
    ]
    context = "\n".join(lines)
    prompt_overhead = len(build_decision_item_payload(payload, ""))
    context_budget = max(500, configured_deap_ai_max_input_chars() - prompt_overhead - 1)
    return limit_ai_input_text(context, context_budget)


def bounded_join(values: List[str], separator: str, max_chars: int) -> str:
    result = ""
    for raw_value in values:
        value = str(raw_value or "").strip()
        if not value:
            continue
        candidate = value if not result else result + separator + value
        if len(candidate) <= max_chars:
            result = candidate
            continue
        remaining = max_chars - len(result) - (len(separator) if result else 0)
        if remaining > 20:
            result = (result + separator if result else "") + value[:remaining]
        break
    return result


def initialize_source_diagnostics(payload: Dict[str, Any], input_text: str) -> None:
    """Capture only metadata that is safe to persist back to the source form."""
    body = str((payload or {}).get("bodyText") or "")
    assistant_id = env_value("DEAP_AI_ASSISTANT_ID", "")
    payload["_sourceDiagnostics"] = {
        "requestId": str((payload or {}).get("requestId") or ""),
        "codeVersion": CODE_VERSION,
        "mainAssistantId": mask_identifier(assistant_id),
        "input": {
            "bodyIncludedInInput": bool(body) and body in str(input_text or ""),
            "inputTruncated": "[AI input truncated;" in str(input_text or ""),
            "inputChars": len(str(input_text or "")),
        },
        "modelResponse": {
            "chars": 0,
            "sha256": "",
        },
        "modelDeclaredRiskCounts": {},
        "parseProtocol": "",
        "rawDetailCount": 0,
        "effectiveDetailCount": 0,
        "droppedDetailCount": 0,
        "defaultedDetailFieldCount": 0,
        "droppedDetailReasons": {},
        "modelStatsConflict": False,
        "parsedDetailCount": 0,
        "writtenDetailCount": None,
        "parseFailureReason": "",
        "jsonError": {},
    }


def record_source_diagnostics_response(payload: Dict[str, Any], ai_text: str) -> None:
    diagnostics = payload.setdefault("_sourceDiagnostics", {})
    diagnostics["modelResponse"] = {
        "chars": len(str(ai_text or "")),
        "sha256": sha256_text(ai_text),
    }


def record_source_diagnostics_parse(payload: Dict[str, Any], parsed: Dict[str, Any]) -> None:
    diagnostics = payload.setdefault("_sourceDiagnostics", {})
    if not parsed.get("parseSuccess"):
        diagnostics["parseProtocol"] = str(parsed.get("parseProtocol") or "")
        diagnostics["rawDetailCount"] = max(0, to_int(parsed.get("rawReviewDetailsCount")))
        diagnostics["effectiveDetailCount"] = 0
        diagnostics["droppedDetailCount"] = max(0, to_int(parsed.get("droppedReviewDetailsCount")))
        diagnostics["defaultedDetailFieldCount"] = 0
        diagnostics["droppedDetailReasons"] = {}
        diagnostics["modelStatsConflict"] = False
        diagnostics["parseFailureReason"] = safe_error(
            parsed.get("errorMessage") or "AI result parse failed", 500
        )
        diagnostics["jsonError"] = {
            "message": safe_error(parsed.get("jsonErrorMessage") or "", 200),
            "line": max(0, to_int(parsed.get("jsonErrorLine"))),
            "column": max(0, to_int(parsed.get("jsonErrorColumn"))),
            "position": max(0, to_int(parsed.get("jsonErrorPosition"))),
            "responseChars": max(0, to_int(parsed.get("jsonResponseChars"))),
            "likelyTruncated": bool(parsed.get("jsonLikelyTruncated")),
        }
        diagnostics["parsedDetailCount"] = 0
        return
    declared = parsed.get("modelDeclaredRiskCounts") or {}
    diagnostics["modelDeclaredRiskCounts"] = {
        "red": to_int(declared.get("red")),
        "yellow": to_int(declared.get("yellow")),
        "blue": to_int(declared.get("blue")),
    }
    effective_count = len(normalizeReviewDetails(parsed.get("details") or []))
    diagnostics["parseProtocol"] = str(parsed.get("parseProtocol") or "")
    diagnostics["rawDetailCount"] = max(0, to_int(parsed.get("rawReviewDetailsCount")))
    diagnostics["effectiveDetailCount"] = max(
        0,
        to_int(parsed.get("normalizedReviewDetailsCount", effective_count)),
    )
    diagnostics["droppedDetailCount"] = max(0, to_int(parsed.get("droppedReviewDetailsCount")))
    diagnostics["defaultedDetailFieldCount"] = max(
        0,
        to_int(parsed.get("defaultedDetailFieldCount")),
    )
    diagnostics["droppedDetailReasons"] = {
        str(reason): max(0, to_int(count))
        for reason, count in dict(parsed.get("droppedDetailReasons") or {}).items()
        if str(reason).strip() and to_int(count) > 0
    }
    diagnostics["modelStatsConflict"] = bool(parsed.get("modelStatsConflict"))
    diagnostics["parsedDetailCount"] = effective_count
    diagnostics["parseFailureReason"] = ""
    diagnostics["jsonError"] = {}


def record_source_diagnostics_writeback(payload: Dict[str, Any], written_detail_count: int) -> None:
    diagnostics = payload.setdefault("_sourceDiagnostics", {})
    diagnostics["writtenDetailCount"] = max(0, to_int(written_detail_count))


def record_source_diagnostics_failure(payload: Dict[str, Any], error: Exception) -> None:
    diagnostics = payload.setdefault("_sourceDiagnostics", {})
    diagnostics.setdefault("requestId", str((payload or {}).get("requestId") or ""))
    diagnostics.setdefault("codeVersion", CODE_VERSION)
    diagnostics.setdefault("mainAssistantId", mask_identifier(env_value("DEAP_AI_ASSISTANT_ID", "")))
    if not diagnostics.get("parseFailureReason"):
        diagnostics["parseFailureReason"] = safe_error(error, 500)


def ensure_review_session_id(payload: Dict[str, Any], request_id: str) -> str:
    """Use a fresh local review session marker; DEAP receives no reusable conversation id."""
    existing = str((payload or {}).get("reviewSessionId") or "").strip()
    if existing:
        return existing
    return "review-{}-{}".format(str(request_id or "unknown")[:80], uuid.uuid4().hex[:12])


def sha256_text(value: Any) -> str:
    return hashlib.sha256(str(value or "").encode("utf-8")).hexdigest()


def build_ai_input_diagnostics(payload: Dict[str, Any], input_text: str) -> Dict[str, Any]:
    body = str((payload or {}).get("bodyText") or "")
    title = str((payload or {}).get("documentTitle") or "")
    summary = str((payload or {}).get("summary") or "")
    attachments = payload_attachment_titles(payload or {})
    body_attachments = extract_body_attachment_titles(body)
    return {
        "queryField": "input",
        "queryChars": len(input_text or ""),
        "querySha256": sha256_text(input_text),
        "documentDataChars": len(body) + len(title) + len(summary),
        "bodyChars": len(body),
        "hasFullBodyInQuery": bool(body) and body in str(input_text or ""),
        "hasTitleInQuery": bool(title) and title in str(input_text or ""),
        "hasSummaryInQuery": bool(summary) and summary in str(input_text or ""),
        "hasUploadedAttachmentsInQuery": bool(attachments) and all(item in str(input_text or "") for item in attachments),
        "hasDocumentAttachmentListInQuery": bool(body_attachments) and all(item in str(input_text or "") for item in body_attachments),
        "inputTruncated": "[AI input truncated;" in str(input_text or ""),
        "reviewSessionId": str((payload or {}).get("reviewSessionId") or ""),
        "conversationMode": "new_request_no_reused_conversation_id",
    }


def log_raw_ai_response(request_id: str, data: Any) -> None:
    """Emit bounded response diagnostics without exposing the complete model response."""
    try:
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        message = {
            "requestId": request_id or "unknown",
            "status": "running",
            "code": "ai_raw_response",
            "codeVersion": CODE_VERSION,
            "rawResponseChars": len(raw),
            "rawResponseSha256": sha256_text(raw),
            "rawResponseOmitted": True,
        }
        print(json.dumps(message, ensure_ascii=False))
    except Exception:
        pass


def call_dingtalk_ai(input_text: str, request_id: str = "", payload: Optional[Dict[str, Any]] = None) -> str:
    api_key = required_env("DEAP_AI_API_KEY")
    assistant_id = required_env("DEAP_AI_ASSISTANT_ID")
    union_id = resolve_deap_union_id(payload or {})
    url = env_value("DEAP_AI_ENDPOINT", DEAP_AI_ENDPOINT)
    limited_input = limit_ai_input_text(input_text)
    input_chars = len(limited_input)
    timeout_seconds = configured_deap_ai_timeout_seconds()
    retry_attempts = configured_deap_ai_retry_attempts()
    if request_id:
        log_background(request_id, "running", "ai_config_done", {
            "provider": "deap",
            "assistantId": mask_identifier(assistant_id),
            "assistantCapability": env_value("DEAP_AI_ASSISTANT_CAPABILITY", "问答"),
            "unionId": mask_identifier(union_id),
            "inputChars": input_chars,
            "timeoutSeconds": timeout_seconds,
            "retryAttempts": retry_attempts,
        })
    headers = {
        "Content-Type": "application/json",
        "Authorization": "Bearer {}".format(api_key),
    }
    body = {
        "input": limited_input,
        "union_id": union_id,
        "assistant_id": assistant_id,
        "stream": False,
    }

    last_error: Optional[Exception] = None
    for attempt in range(1, retry_attempts + 1):
        attempt_started_at = time.time()
        try:
            if request_id:
                log_background(request_id, "running", "ai_request_start", {
                    "attempt": attempt,
                    "retryAttempts": retry_attempts,
                    "inputChars": input_chars,
                    "timeoutSeconds": timeout_seconds,
                    "assistantId": mask_identifier(assistant_id),
                    "unionId": mask_identifier(union_id),
                    **build_ai_input_diagnostics(payload or {}, limited_input),
                })
            resp = http_post(url, headers=headers, json_body=body, timeout_seconds=timeout_seconds)
            elapsed_ms = int((time.time() - attempt_started_at) * 1000)
            if request_id:
                log_background(request_id, "running", "ai_http_done", {
                    "attempt": attempt,
                    "statusCode": getattr(resp, "status_code", None),
                    "elapsedMs": elapsed_ms,
                })
            if resp.status_code >= 400:
                error = ReviewError(
                    "DEAP_AI_HTTP_ERROR",
                    "DEAP AI HTTP {}; inputChars={}{}".format(
                        resp.status_code,
                        input_chars,
                        summarize_http_response(resp),
                    ),
                )
                setattr(error, "retryable", should_retry_deap_ai_status(resp.status_code))
                raise error
            data = resp.json()
            if request_id:
                log_raw_ai_response(request_id, data)
            text = read_deap_ai_text(data)
            if not text:
                raise ReviewError("DEAP_AI_EMPTY", "DEAP AI returned empty text")
            if request_id:
                log_background(request_id, "running", "ai_response_parsed", {
                    "attempt": attempt,
                    "aiTextChars": len(text),
                })
            return text
        except Exception as exc:
            last_error = exc
            elapsed_ms = int((time.time() - attempt_started_at) * 1000)
            if request_id:
                log_background(request_id, "running", "ai_attempt_failed", {
                    "attempt": attempt,
                    "retryAttempts": retry_attempts,
                    "elapsedMs": elapsed_ms,
                    "errorCode": getattr(exc, "code", exc.__class__.__name__),
                    "error": safe_error(exc, 120),
                    "retrying": attempt < retry_attempts and should_retry_deap_ai_error(exc),
                })
            if attempt < retry_attempts and should_retry_deap_ai_error(exc):
                time.sleep(attempt)
                continue
            break

    if isinstance(last_error, ReviewError):
        raise last_error
    raise ReviewError("DEAP_AI_CALL_FAILED", "DEAP AI call failed") from last_error


def build_ai_parse_retry_input(input_text: str, parse_error: Any) -> str:
    parse_result = parse_error if isinstance(parse_error, dict) else {}
    error_message = (
        parse_result.get("errorMessage")
        if parse_result
        else parse_error
    )
    correction_lines = [
        "",
        "【输出纠正要求】",
        "上一次输出格式不合格：{}".format(str(error_message or "审查结果格式不完整")[:300]),
        "请重新输出一个完整、合法的JSON对象。禁止输出Markdown代码块、解释、"
        "推理过程、自问自答、复核草稿、自我修正、检索过程或元分析文字。",
        '根节点必须符合：{"schemaVersion":"1.0","documentSummary":"",'
        '"reviewConclusion":"通过","riskSummary":"","redCount":0,'
        '"yellowCount":0,"blueCount":0,"details":[]}',
        "details必须存在且为数组；每项使用issueTitle、riskLevel、rule、location、"
        "originalSnippet、description、suggestion、handleType字段。",
        *ai_review_detail_output_policy_lines(),
    ]
    if parse_result.get("jsonLikelyTruncated"):
        correction_lines.extend([
            "上一响应疑似因内容过长被截断，请显著压缩输出。",
            "details必须完整列出所有实际命中的不同风险；优先保留红色风险，其次保留黄色预警和蓝色提示；"
            "合并同一问题的重复规则，不得用数量上限截断审查结果。",
            "issueTitle、rule、location各不超过40字，originalSnippet不超过80字，"
            "description和suggestion各不超过120字。",
        ])
    correction = "\n".join(correction_lines)
    max_length = configured_deap_ai_max_input_chars()
    keep_length = max(100, max_length - len(correction))
    return limit_ai_input_text(input_text, keep_length) + correction


def call_and_parse_ai_review(
    input_text: str,
    request_id: str = "",
    payload: Optional[Dict[str, Any]] = None,
) -> Tuple[str, Dict[str, Any]]:
    attempts = configured_deap_ai_parse_attempts()
    current_input = str(input_text or "")
    ai_text = ""
    parsed: Dict[str, Any] = {
        "parseSuccess": False,
        "errorMessage": "AI返回为空",
    }
    for attempt in range(1, attempts + 1):
        ai_text = call_dingtalk_ai(
            current_input,
            request_id=request_id,
            payload=payload,
        )
        parsed = parse_ai_review_text(ai_text)
        if parsed.get("parseSuccess"):
            return ai_text, parsed
        if attempt >= attempts:
            break
        if request_id:
            log_background(request_id, "running", "ai_parse_retry", {
                "attempt": attempt,
                "parseAttempts": attempts,
                "errorCode": str(parsed.get("errorCode") or ""),
                "error": safe_error(parsed.get("errorMessage") or "AI result format is incomplete", 300),
                "jsonLikelyTruncated": bool(parsed.get("jsonLikelyTruncated")),
                "jsonErrorPosition": max(0, to_int(parsed.get("jsonErrorPosition"))),
                "jsonResponseChars": max(0, to_int(parsed.get("jsonResponseChars"))),
            })
        current_input = build_ai_parse_retry_input(
            input_text,
            parsed,
        )
    return ai_text, parsed


def run_ai_review_pipeline(payload: Dict[str, Any], request_id: str = "") -> Dict[str, Any]:
    plan = build_review_execution_plan(payload)
    chunks = list(plan.get("chunks") or [])
    first_input = str((chunks[0] if chunks else {}).get("input") or "")
    initialize_source_diagnostics(payload, first_input)
    record_review_plan_diagnostics(payload, plan)

    decision_context = build_decision_item_context(payload, plan)
    decision_item_result = call_decision_item_assistant_safely(payload, decision_context)
    if isinstance(decision_item_result, dict):
        payload["_decisionItemResult"] = decision_item_result

    if plan.get("reviewMode") == "single":
        if request_id:
            log_background(request_id, "running", "ai_call_start", {
                "reviewMode": "single",
                "inputChars": len(first_input),
                "inputBytes": len(first_input.encode("utf-8")),
            })
        ai_text, parsed = call_and_parse_ai_review(
            first_input,
            request_id=request_id,
            payload=payload,
        )
        record_source_diagnostics_response(payload, ai_text)
        record_source_diagnostics_parse(payload, parsed)
        if request_id:
            log_background(request_id, "running", "ai_call_done", {
                "reviewMode": "single",
                "aiTextChars": len(ai_text),
            })
        if not parsed.get("parseSuccess"):
            raise ReviewError(
                "AI_PARSE_FAILED",
                parsed.get("errorMessage") or "AI result format is incomplete",
            )
        return parsed

    parsed_chunks: List[Dict[str, Any]] = []
    response_hashes: List[str] = []
    response_chars = 0
    diagnostics = payload.setdefault("_sourceDiagnostics", {}).setdefault("chunking", {})
    for chunk in chunks:
        chunk_index = to_int(chunk.get("index"))
        input_text = str(chunk.get("input") or "")
        if request_id:
            log_background(request_id, "running", "review_chunk_start", {
                "chunkIndex": chunk_index,
                "chunkCount": len(chunks),
                "inputChars": len(input_text),
                "querySha256": sha256_text(input_text),
            })
        try:
            ai_text, parsed = call_and_parse_ai_review(
                input_text,
                request_id=request_id,
                payload=payload,
            )
        except Exception as exc:
            diagnostics["failedChunkIndex"] = chunk_index
            diagnostics["successfulChunkCount"] = len(parsed_chunks)
            if request_id:
                log_background(request_id, "failed", "review_chunk_failed", {
                    "chunkIndex": chunk_index,
                    "chunkCount": len(chunks),
                    "errorCode": str(getattr(exc, "code", exc.__class__.__name__)),
                    "error": safe_error(exc, 300),
                })
            raise
        response_chars += len(ai_text)
        response_hashes.append(sha256_text(ai_text))
        if not parsed.get("parseSuccess"):
            diagnostics["failedChunkIndex"] = chunk_index
            diagnostics["successfulChunkCount"] = len(parsed_chunks)
            record_source_diagnostics_parse(payload, parsed)
            if request_id:
                log_background(request_id, "failed", "review_chunk_failed", {
                    "chunkIndex": chunk_index,
                    "chunkCount": len(chunks),
                    "errorCode": str(parsed.get("errorCode") or "AI_PARSE_FAILED"),
                    "error": safe_error(parsed.get("errorMessage") or "AI result format is incomplete", 300),
                })
            raise ReviewError(
                "AI_CHUNK_PARSE_FAILED",
                "chunk {}/{} failed: {}".format(
                    chunk_index,
                    len(chunks),
                    parsed.get("errorMessage") or "AI result format is incomplete",
                ),
            )
        parsed_chunks.append(parsed)
        diagnostics["successfulChunkCount"] = len(parsed_chunks)
        if request_id:
            log_background(request_id, "running", "review_chunk_success", {
                "chunkIndex": chunk_index,
                "chunkCount": len(chunks),
                "aiTextChars": len(ai_text),
                "detailCount": len(parsed.get("details") or []),
            })

    merged_without_global, initial_deduplicated = merge_chunk_review_results(
        payload,
        parsed_chunks,
        {},
    )
    global_input = build_global_review_input(payload, plan, parsed_chunks, merged_without_global)
    if len(global_input) > configured_deap_ai_max_input_chars():
        raise ReviewError(
            "AI_GLOBAL_INPUT_TOO_LARGE",
            "global review input exceeds safe {} character limit".format(
                configured_deap_ai_max_input_chars()
            ),
        )
    diagnostics["globalValidationRun"] = True
    diagnostics["globalValidationInputChars"] = len(global_input)
    if request_id:
        log_background(request_id, "running", "review_global_validation_start", {
            "inputChars": len(global_input),
            "chunkCount": len(chunks),
        })
    try:
        global_text, global_result = call_and_parse_global_review(
            global_input,
            request_id=request_id,
            payload=payload,
        )
    except Exception as exc:
        diagnostics["globalValidationSuccess"] = False
        if request_id:
            log_background(request_id, "failed", "review_global_validation_failed", {
                "errorCode": str(getattr(exc, "code", exc.__class__.__name__)),
                "error": safe_error(exc, 300),
            })
        raise
    response_chars += len(global_text)
    response_hashes.append(sha256_text(global_text))
    if not global_result.get("parseSuccess"):
        diagnostics["globalValidationSuccess"] = False
        record_source_diagnostics_parse(payload, global_result)
        if request_id:
            log_background(request_id, "failed", "review_global_validation_failed", {
                "errorCode": str(global_result.get("errorCode") or "AI_GLOBAL_PARSE_FAILED"),
                "error": safe_error(global_result.get("errorMessage") or "global review failed", 300),
            })
        raise ReviewError(
            "AI_GLOBAL_REVIEW_FAILED",
            global_result.get("errorMessage") or "global review result format is incomplete",
        )
    diagnostics["globalValidationSuccess"] = True
    if request_id:
        log_background(request_id, "running", "review_global_validation_success", {
            "aiTextChars": len(global_text),
            "crossChunkDetailCount": len(global_result.get("details") or []),
        })

    merged, final_deduplicated = merge_chunk_review_results(
        payload,
        parsed_chunks,
        global_result,
    )
    diagnostics["deduplicatedCount"] = max(initial_deduplicated, final_deduplicated)
    diagnostics["failedChunkIndex"] = 0
    payload.setdefault("_sourceDiagnostics", {})["modelResponse"] = {
        "chars": response_chars,
        "sha256": sha256_text("|".join(response_hashes)),
    }
    record_source_diagnostics_parse(payload, merged)
    if request_id:
        log_background(request_id, "running", "review_merge_success", {
            "chunkCount": len(chunks),
            "detailCount": len(merged.get("details") or []),
            "deduplicatedCount": final_deduplicated,
        })
    return merged


def record_review_plan_diagnostics(payload: Dict[str, Any], plan: Dict[str, Any]) -> None:
    chunks = list((plan or {}).get("chunks") or [])
    source = payload.setdefault("_sourceDiagnostics", {})
    source["input"] = {
        "bodyIncludedInInput": bool(
            plan.get("reviewMode") == "single"
            and str(payload.get("bodyText") or "")
            and str(payload.get("bodyText") or "") in str((chunks[0] if chunks else {}).get("input") or "")
        ),
        "inputTruncated": False,
        "inputChars": to_int(plan.get("originalInputChars")),
    }
    source["chunking"] = {
        "reviewMode": str(plan.get("reviewMode") or "single"),
        "originalInputChars": to_int(plan.get("originalInputChars")),
        "originalBodyChars": to_int(plan.get("originalBodyChars")),
        "safeInputChars": to_int(plan.get("safeInputChars")),
        "chunkCount": len(chunks),
        "chunkInputChars": [len(str(chunk.get("input") or "")) for chunk in chunks],
        "successfulChunkCount": 0,
        "failedChunkIndex": 0,
        "deduplicatedCount": 0,
        "globalValidationRun": False,
        "globalValidationSuccess": False,
    }


def build_global_review_input(
    payload: Dict[str, Any],
    plan: Dict[str, Any],
    parsed_chunks: List[Dict[str, Any]],
    merged: Dict[str, Any],
) -> str:
    chunk_summaries = [
        "{}. {}".format(index + 1, normalize_document_summary(item.get("documentSummary")) or "无摘要")
        for index, item in enumerate(parsed_chunks)
    ]
    detail_indexes: List[str] = []
    for item in list((merged or {}).get("details") or []):
        detail_indexes.append(
            "{}|{}|{}|{}".format(
                canonicalRiskLevel(item.get("riskLevel")),
                clean_ai_reference_text(item.get("rule")),
                clean_ai_reference_text(item.get("issueTitle")),
                clean_detail_output_text(item.get("originalSnippet")),
            )
        )
    return "\n".join([
        "你是长公文全局一致性复核助手。请只识别必须结合多个片段才能确认的金额、"
        "日期、主体、附件或审批关系冲突，不要重复已有的片段内问题。",
        "只输出严格 JSON，不要输出 Markdown、解释、推理过程或其它文字。",
        'JSON格式：{"documentSummary":"","crossChunkDetails":[]}',
        "crossChunkDetails每项字段为issueTitle、riskLevel、rule、location、"
        "originalSnippet、description、suggestion、handleType；无新增问题时返回空数组。",
        "标题：{}".format(str(payload.get("documentTitle") or "")[:300]),
        "公文类型：{}".format(str(payload.get("documentType") or "")[:80]),
        "来源摘要：{}".format(str(payload.get("summary") or "")[:600]),
        "章节提纲：{}".format(str((plan or {}).get("outline") or "未识别")),
        "全文关键事实：{}".format(str((plan or {}).get("globalFacts") or "未提取到")),
        "各片摘要：",
        bounded_join(chunk_summaries, "\n", 1800),
        "已有问题索引：",
        bounded_join(detail_indexes, "\n", 2400) or "无",
    ])


def call_and_parse_global_review(
    input_text: str,
    request_id: str = "",
    payload: Optional[Dict[str, Any]] = None,
) -> Tuple[str, Dict[str, Any]]:
    attempts = configured_deap_ai_parse_attempts()
    ai_text = ""
    parsed: Dict[str, Any] = {
        "parseSuccess": False,
        "errorCode": "AI_GLOBAL_EMPTY",
        "errorMessage": "global review returned empty text",
    }
    current_input = str(input_text or "")
    for attempt in range(1, attempts + 1):
        ai_text = call_dingtalk_ai(current_input, request_id=request_id, payload=payload)
        parsed = parse_global_review_text(ai_text)
        if parsed.get("parseSuccess"):
            return ai_text, parsed
        if attempt < attempts:
            correction = (
                "\n【输出纠正要求】上一次输出格式不合格。请只输出"
                '{"documentSummary":"","crossChunkDetails":[]}格式的完整合法JSON。'
            )
            current_input = limit_ai_input_text(
                str(input_text or "") + correction,
                configured_deap_ai_max_input_chars(),
            )
    return ai_text, parsed


def parse_global_review_text(raw_text: str) -> Dict[str, Any]:
    text = normalize_text(raw_text).lstrip("\ufeff").strip()
    json_text = extract_complete_ai_review_json_text(text)
    if json_text is None:
        return {
            "parseSuccess": False,
            "errorCode": "AI_GLOBAL_JSON_MISSING",
            "errorMessage": "global review must return a JSON object",
        }
    try:
        value = json.loads(json_text)
    except json.JSONDecodeError as exc:
        try:
            value = json.loads(json_text, strict=False)
        except json.JSONDecodeError:
            sequence_parsed = parse_global_review_json_prefix_sequence(json_text)
            if sequence_parsed is not None:
                sequence_parsed["jsonRelaxedControlChars"] = (
                    str(getattr(exc, "msg", "") or "") == "Invalid control character at"
                )
                return sequence_parsed
            return {
                "parseSuccess": False,
                "errorCode": "AI_GLOBAL_JSON_INVALID",
                "errorMessage": "global review JSON is invalid",
                **build_json_decode_diagnostics(json_text, exc),
            }
        parsed = parse_global_review_json(value)
        parsed["jsonRelaxedControlChars"] = True
        return parsed
    parsed = parse_global_review_json(value)
    parsed["jsonRelaxedControlChars"] = False
    return parsed


def parse_global_review_json_prefix_sequence(text: str) -> Optional[Dict[str, Any]]:
    value = str(text or "")
    decoder = json.JSONDecoder(strict=False)
    decoded_values: List[Any] = []
    position = 0
    trailing = ""
    while position < len(value):
        while position < len(value) and value[position].isspace():
            position += 1
        if position >= len(value):
            break
        try:
            decoded, end_position = decoder.raw_decode(value, position)
        except json.JSONDecodeError:
            trailing = value[position:]
            break
        decoded_values.append(decoded)
        position = end_position

    valid_results: List[Tuple[int, Dict[str, Any]]] = []
    for index, decoded in enumerate(decoded_values):
        parsed = parse_global_review_json(decoded)
        if parsed.get("parseSuccess"):
            valid_results.append((index, parsed))
    if not valid_results:
        return None

    selected_index, selected = valid_results[-1]
    selected["jsonDecodedObjectCount"] = len(decoded_values)
    selected["jsonSelectedObjectIndex"] = selected_index
    selected["jsonMultipleObjects"] = len(decoded_values) > 1
    selected["jsonTrailingContentIgnored"] = bool(trailing.strip())
    selected["jsonTrailingChars"] = len(trailing)
    return selected


def parse_global_review_json(value: Any) -> Dict[str, Any]:
    if not isinstance(value, dict) or not isinstance(value.get("crossChunkDetails"), list):
        return {
            "parseSuccess": False,
            "errorCode": "AI_GLOBAL_DETAILS_INVALID",
            "errorMessage": "global review must contain crossChunkDetails array",
        }
    details, diagnostics = normalize_ai_review_details(value.get("crossChunkDetails") or [])
    result = {
        "parseSuccess": True,
        "parseProtocol": "global-json-v1",
        "documentSummary": normalize_document_summary(value.get("documentSummary")),
        "details": normalizeReviewDetails(sanitize_details(details)),
        **diagnostics,
    }
    refresh_parsed_review_counts(result)
    return result


def merge_chunk_review_results(
    payload: Dict[str, Any],
    parsed_chunks: List[Dict[str, Any]],
    global_result: Dict[str, Any],
) -> Tuple[Dict[str, Any], int]:
    raw_details: List[Dict[str, Any]] = []
    raw_count = 0
    dropped_count = 0
    for parsed in parsed_chunks:
        values = list((parsed or {}).get("details") or [])
        raw_count += to_int((parsed or {}).get("rawReviewDetailsCount")) or len(values)
        dropped_count += to_int((parsed or {}).get("droppedReviewDetailsCount"))
        raw_details.extend(values)
    global_details = list((global_result or {}).get("details") or [])
    raw_count += len(global_details)
    raw_details.extend(global_details)
    details, deduplicated = deduplicate_review_details(raw_details)
    generated_summary = normalize_document_summary((global_result or {}).get("documentSummary"))
    if not generated_summary:
        generated_summary = normalize_document_summary((payload or {}).get("summary"))
    if not generated_summary:
        generated_summary = normalize_document_summary(
            "；".join(
                normalize_document_summary(item.get("documentSummary"))
                for item in parsed_chunks
                if normalize_document_summary(item.get("documentSummary"))
            )
        )
    merged = {
        "parseSuccess": True,
        "parseProtocol": "chunked-json-v1",
        "documentSummary": generated_summary,
        "details": details,
        "rawReviewDetailsCount": raw_count,
        "droppedReviewDetailsCount": dropped_count,
        "deduplicatedReviewDetailsCount": deduplicated,
    }
    refresh_parsed_review_counts(merged)
    return merged, deduplicated


def deduplicate_review_details(details: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], int]:
    kept: List[Dict[str, Any]] = []
    fingerprints: List[Tuple[str, str, str, str]] = []
    deduplicated = 0
    for raw_detail in normalize_detail_defaults(normalizeReviewDetails(details)):
        detail = dict(raw_detail)
        fingerprint = review_detail_fingerprint(detail)
        duplicate_index = -1
        for index, existing in enumerate(fingerprints):
            if review_detail_fingerprints_match(existing, fingerprint):
                duplicate_index = index
                break
        if duplicate_index < 0:
            kept.append(detail)
            fingerprints.append(fingerprint)
            continue
        deduplicated += 1
        kept[duplicate_index] = prefer_review_detail(kept[duplicate_index], detail)
        fingerprints[duplicate_index] = review_detail_fingerprint(kept[duplicate_index])
    return kept, deduplicated


def review_detail_fingerprint(detail: Dict[str, Any]) -> Tuple[str, str, str, str]:
    rule_text = str(detail.get("rule") or "").upper()
    rule_ids = re.findall(r"(?<![A-Z0-9])(?:P|B|F|K|W)\d+(?!\d)", rule_text)
    rule_key = "|".join(rule_ids) or compact_review_detail_text(rule_text)
    return (
        rule_key,
        compact_review_detail_text(detail.get("issueTitle")),
        compact_review_detail_text(detail.get("location")),
        compact_review_detail_text(detail.get("originalSnippet")),
    )


def compact_review_detail_text(value: Any) -> str:
    return re.sub(r"[\W_]+", "", str(value or ""), flags=re.UNICODE).casefold()


def review_detail_fingerprints_match(
    left: Tuple[str, str, str, str],
    right: Tuple[str, str, str, str],
) -> bool:
    left_rule, left_title, left_location, left_snippet = left
    right_rule, right_title, right_location, right_snippet = right
    snippet_matches = bool(
        left_snippet
        and right_snippet
        and (
            left_snippet == right_snippet
            or left_snippet in right_snippet
            or right_snippet in left_snippet
        )
    )
    if left_rule and right_rule and left_rule == right_rule and snippet_matches:
        return True
    return bool(
        left_title
        and right_title
        and left_title == right_title
        and left_location == right_location
        and (snippet_matches or not left_snippet or not right_snippet)
    )


def prefer_review_detail(left: Dict[str, Any], right: Dict[str, Any]) -> Dict[str, Any]:
    severity = {"红色风险": 3, "黄色预警": 2, "蓝色提示": 1}
    left_score = severity.get(canonicalRiskLevel(left.get("riskLevel")), 0)
    right_score = severity.get(canonicalRiskLevel(right.get("riskLevel")), 0)
    if right_score > left_score:
        preferred, fallback = dict(right), dict(left)
    elif right_score < left_score:
        preferred, fallback = dict(left), dict(right)
    else:
        left_completeness = sum(len(str(value or "")) for value in left.values())
        right_completeness = sum(len(str(value or "")) for value in right.values())
        preferred, fallback = (
            (dict(right), dict(left))
            if right_completeness > left_completeness
            else (dict(left), dict(right))
        )
    for key in (
        "issueTitle", "riskLevel", "rule", "location", "originalSnippet",
        "description", "suggestion", "handleType",
    ):
        if not str(preferred.get(key) or "").strip() and str(fallback.get(key) or "").strip():
            preferred[key] = fallback[key]
    return preferred


def build_decision_item_payload(payload: Dict[str, Any], ai_input_text: str) -> str:
    options_text = "、".join(DECISION_ITEM_OPTIONS)
    level_options_text = "、".join(DECISION_LEVEL_OPTIONS)
    source_form = str(payload.get("sourceFormUuid") or payload.get("formUuid") or "")
    lines = [
        "你是公文决策事项识别 AI 助手。请基于已学习的最新规则识别决策事项分类与事项决策级别。",
        "只能从以下固定枚举中选择 1 到 3 项：{}".format(options_text),
        "事项决策级别只能从以下固定枚举中选择 1 项：{}".format(level_options_text),
        "如果无法确定，请将 manualReviewRequired 设为 true，并说明 manualReviewReason。",
        "请只输出严格 JSON，不要输出 Markdown、解释文字或代码块。",
        "JSON 格式：",
        '{"decisionCategories":[{"name":"数智化转型","role":"primary","confidence":0.88,"reason":"判断依据","evidence":["原文依据"]}],"primaryCategory":"数智化转型","categoryNames":["数智化转型"],"decisionLevel":{"name":"核心决策","confidence":0.88,"reason":"判断依据","evidence":["原文依据"]},"businessSubstance":"一句话概括业务实质","financeLabelAllowed":false,"financeLabelReason":"判断原因","manualReviewRequired":false,"manualReviewReason":"","warnings":[]}',
        "",
        "表单来源：{}".format(source_form),
        "公文上下文：",
        str(ai_input_text or "").strip(),
    ]
    return "\n".join(lines)


def call_decision_item_assistant(raw_payload: Dict[str, Any], ai_input_text: str) -> str:
    payload = raw_payload or {}
    api_key = required_env("DEAP_AI_API_KEY")
    assistant_id = env_value(DEAP_DECISION_AI_ASSISTANT_ID_ENV, DEAP_DECISION_AI_ASSISTANT_ID_DEFAULT)
    if not assistant_id:
        raise ReviewError("ENV_MISSING", "{} is not configured".format(DEAP_DECISION_AI_ASSISTANT_ID_ENV))
    union_id = resolve_deap_union_id(payload)
    url = env_value("DEAP_AI_ENDPOINT", DEAP_AI_ENDPOINT)
    decision_input = build_decision_item_payload(payload, ai_input_text)
    limited_input = limit_ai_input_text(decision_input, configured_deap_ai_max_input_chars())
    input_chars = len(limited_input)
    timeout_seconds = configured_deap_ai_timeout_seconds()
    retry_attempts = configured_deap_ai_retry_attempts()
    headers = {
        "Content-Type": "application/json",
        "Authorization": "Bearer {}".format(api_key),
    }
    body = {
        "input": limited_input,
        "union_id": union_id,
        "assistant_id": assistant_id,
        "stream": False,
    }

    last_error: Optional[Exception] = None
    for attempt in range(1, retry_attempts + 1):
        attempt_started_at = time.time()
        try:
            resp = http_post(url, headers=headers, json_body=body, timeout_seconds=timeout_seconds)
            if resp.status_code >= 400:
                error = ReviewError(
                    "DEAP_DECISION_AI_HTTP_ERROR",
                    "DEAP decision AI HTTP {}; inputChars={}{}".format(
                        resp.status_code,
                        input_chars,
                        summarize_http_response(resp),
                    ),
                )
                setattr(error, "retryable", should_retry_deap_ai_status(resp.status_code))
                raise error
            data = resp.json()
            text = read_deap_ai_text(data)
            if not text:
                raise ReviewError("DEAP_DECISION_AI_EMPTY", "DEAP decision AI returned empty text")
            return text
        except Exception as exc:
            last_error = exc
            if attempt < retry_attempts and should_retry_deap_ai_error(exc):
                time.sleep(attempt)
                continue
            break

    if isinstance(last_error, ReviewError):
        raise last_error
    raise ReviewError("DEAP_DECISION_AI_CALL_FAILED", "DEAP decision AI call failed") from last_error


def call_decision_item_assistant_safely(payload: Dict[str, Any], ai_input_text: str) -> Dict[str, Any]:
    request_id = str((payload or {}).get("requestId") or "unknown")
    if not env_bool(DECISION_ITEM_AI_ENABLED_ENV, True):
        log_background(request_id, "running", "decision_item_assistant_disabled")
        return build_decision_item_failure(
            "DECISION_ITEM_DISABLED",
            "decision item assistant disabled",
            enabled=False,
            skipped=True,
        )

    missing = []
    if not env_value("DEAP_AI_API_KEY", ""):
        missing.append("DEAP_AI_API_KEY")
    assistant_id = env_value(DEAP_DECISION_AI_ASSISTANT_ID_ENV, DEAP_DECISION_AI_ASSISTANT_ID_DEFAULT)
    if not assistant_id:
        missing.append(DEAP_DECISION_AI_ASSISTANT_ID_ENV)
    union_id = first_non_empty([
        (payload or {}).get("union_id"),
        (payload or {}).get("unionId"),
        env_value("DEAP_AI_UNION_ID", ""),
    ])
    if not union_id:
        missing.append("DEAP_AI_UNION_ID")
    if missing:
        log_background(request_id, "warning", "decision_item_assistant_config_missing", {
            "missing": missing,
        })
        return build_decision_item_failure(
            "DECISION_ITEM_CONFIG_MISSING",
            "decision item assistant config missing: {}".format(", ".join(missing)),
            skipped=True,
        )

    try:
        prompt_text = build_decision_item_payload(payload, ai_input_text)
        log_background(request_id, "running", "decision_item_assistant_call_start", {
            "assistantId": mask_identifier(assistant_id),
            "unionId": mask_identifier(union_id),
            "inputChars": len(limit_ai_input_text(prompt_text, configured_deap_ai_max_input_chars())),
        })
        raw_text = call_decision_item_assistant(payload, ai_input_text)
        log_background(request_id, "running", "decision_item_assistant_call_success", {
            "aiTextChars": len(raw_text),
        })
        normalized = normalize_decision_item_result(raw_text)
        if normalized.get("success"):
            log_background(request_id, "running", "decision_item_normalize_success", {
                "candidateCount": len(normalized.get("decisionItems") or []),
                "hasDecisionLevel": bool(normalized.get("decisionLevel")),
            })
        else:
            log_background(request_id, "warning", "decision_item_normalize_failed", {
                "errorCode": normalized.get("errorCode"),
                "errorMessage": normalized.get("errorMessage"),
                "aiTextChars": len(raw_text),
                "aiTextSha256": sha256_text(raw_text),
            })
        validated = validate_decision_item_result(normalized)
        if validated.get("success"):
            log_background(request_id, "running", "decision_item_validate_success", {
                "categoryNames": validated.get("categoryNames") or [],
                "primaryCategory": validated.get("primaryCategory"),
                "decisionLevel": validated.get("decisionLevel"),
                "manualReviewRequired": bool(validated.get("manualReviewRequired")),
                "warnings": list(validated.get("warnings") or [])[:5],
            })
        else:
            log_background(request_id, "warning", "decision_item_validate_failed", {
                "errorCode": validated.get("errorCode"),
                "errorMessage": validated.get("errorMessage"),
                "warnings": list(validated.get("warnings") or [])[:5],
                "aiTextChars": len(raw_text),
                "aiTextSha256": sha256_text(raw_text),
            })
        return validated
    except Exception as exc:
        log_background(request_id, "warning", "decision_item_assistant_call_failed", {
            "errorCode": getattr(exc, "code", exc.__class__.__name__),
            "error": safe_error(exc, 160),
        })
        return build_decision_item_failure(
            getattr(exc, "code", "DECISION_ITEM_CALL_FAILED"),
            safe_error(exc, 160),
        )


def build_decision_item_failure(
    error_code: str,
    error_message: str,
    enabled: bool = True,
    skipped: bool = False,
    call_success: bool = False,
    parse_success: bool = False,
    raw_preview: str = "",
    warnings: Optional[List[str]] = None,
) -> Dict[str, Any]:
    manual_required = True if enabled and not skipped else False
    return {
        "success": False,
        "enabled": enabled,
        "skipped": skipped,
        "callSuccess": call_success,
        "parseSuccess": parse_success,
        "decisionItems": [],
        "primaryItem": "",
        "decisionCategories": [],
        "categoryNames": [],
        "primaryCategory": "",
        "decisionLevel": "",
        "decisionLevelConfidence": 0,
        "decisionLevelReason": "",
        "businessSubstance": "",
        "financeLabelAllowed": None,
        "financeLabelReason": "",
        "manualReviewRequired": manual_required,
        "manualReviewReason": error_message if manual_required else "",
        "needManualConfirm": manual_required,
        "summary": "",
        "warnings": list(warnings or []),
        "rawPreview": raw_preview[:500],
        "errorCode": error_code,
        "errorMessage": error_message,
    }


def normalize_decision_item_result(raw: Any) -> Dict[str, Any]:
    raw_preview = decision_raw_preview(raw)
    try:
        data = unwrap_decision_item_data(raw)
        if isinstance(data, str):
            return build_decision_item_failure(
                "DECISION_ITEM_PARSE_FAILED",
                "decision item assistant did not return valid JSON",
                call_success=True,
                parse_success=False,
                raw_preview=raw_preview,
            )
        items_source = extract_decision_item_items_source(data)
        items = [normalize_decision_item_entry(item) for item in items_source]
        items = [item for item in items if item.get("item")]
        decision_level = extract_decision_level_result(data)
        manual_required = extract_decision_need_manual_confirm(data)
        manual_reason = normalize_decision_text(extract_decision_manual_review_reason(data))
        warnings = extract_decision_warnings(data)
        return {
            "success": True,
            "enabled": True,
            "skipped": False,
            "callSuccess": True,
            "parseSuccess": True,
            "decisionItems": items,
            "decisionCategories": items,
            "categoryNames": [item.get("item") for item in items if item.get("item")],
            "primaryCategory": normalize_decision_item_name(extract_primary_decision_category(data)),
            "primaryItem": normalize_decision_item_name(extract_primary_decision_category(data)),
            "decisionLevel": decision_level.get("name", ""),
            "decisionLevelConfidence": decision_level.get("confidence", 0),
            "decisionLevelReason": decision_level.get("reason", ""),
            "decisionLevelEvidence": decision_level.get("evidence", ""),
            "businessSubstance": normalize_decision_text(extract_decision_business_substance(data)),
            "financeLabelAllowed": extract_decision_optional_bool(data, "financeLabelAllowed"),
            "financeLabelReason": normalize_decision_text(data.get("financeLabelReason") if isinstance(data, dict) else ""),
            "manualReviewRequired": manual_required,
            "manualReviewReason": manual_reason,
            "needManualConfirm": manual_required,
            "summary": normalize_decision_text(extract_decision_summary(data)),
            "warnings": warnings,
            "rawPreview": raw_preview,
            "errorCode": "",
            "errorMessage": "",
        }
    except Exception as exc:
        return build_decision_item_failure(
            "DECISION_ITEM_NORMALIZE_FAILED",
            safe_error(exc, 160),
            call_success=True,
            parse_success=False,
            raw_preview=raw_preview,
        )


def validate_decision_item_result(result: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(result, dict) or not result.get("success"):
        return build_decision_item_failure(
            str((result or {}).get("errorCode") or "DECISION_ITEM_VALIDATE_FAILED"),
            str((result or {}).get("errorMessage") or "decision item result is not normalized"),
            skipped=bool((result or {}).get("skipped")),
            enabled=bool((result or {}).get("enabled", True)),
            call_success=bool((result or {}).get("callSuccess")),
            parse_success=bool((result or {}).get("parseSuccess")),
            raw_preview=str((result or {}).get("rawPreview") or ""),
            warnings=list((result or {}).get("warnings") or []),
        )

    merged: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    warnings = list(result.get("warnings") or [])
    invalid_items: List[str] = []
    for raw_item in result.get("decisionItems") or []:
        item = normalize_decision_item_name((raw_item or {}).get("item"))
        if item not in DECISION_ITEM_OPTIONS:
            if item:
                invalid_items.append(item)
            continue
        confidence = normalize_decision_confidence((raw_item or {}).get("confidence"))
        basis = normalize_decision_text((raw_item or {}).get("basis"))
        if item not in merged:
            merged[item] = {
                "item": item,
                "confidence": confidence,
                "basis": basis,
                "_index": len(order),
            }
            order.append(item)
            continue
        if confidence > float(merged[item].get("confidence") or 0):
            merged[item]["confidence"] = confidence
        if basis and not str(merged[item].get("basis") or "").strip():
            merged[item]["basis"] = basis

    valid_items = [merged[item] for item in order]
    if invalid_items:
        warnings.append("AI returned invalid decision categories: {}".format("、".join(unique_strings(invalid_items))))
    if len(valid_items) > 3:
        warnings.append("AI returned more than 3 decision categories; kept the first 3")
        valid_items = valid_items[:3]
    if not valid_items:
        return build_decision_item_failure(
            "DECISION_ITEM_VALIDATE_FAILED",
            "no valid decision item matched configured options",
            call_success=bool(result.get("callSuccess", True)),
            parse_success=bool(result.get("parseSuccess", True)),
            raw_preview=str(result.get("rawPreview") or ""),
            warnings=warnings,
        )

    category_names = [str(item.get("item") or "").strip() for item in valid_items if str(item.get("item") or "").strip()]
    primary_name = normalize_decision_item_name(first_non_empty([
        result.get("primaryCategory"),
        result.get("primaryItem"),
    ]))
    if primary_name not in category_names:
        if primary_name:
            warnings.append("AI primaryCategory was not a valid selected category: {}".format(primary_name))
        primary_name = category_names[0] if category_names else ""

    decision_level_name = normalize_decision_level_name(result.get("decisionLevel"))
    raw_decision_level = normalize_decision_text(result.get("decisionLevel"))
    manual_required = bool(result.get("manualReviewRequired") or result.get("needManualConfirm"))
    manual_reason = normalize_decision_text(result.get("manualReviewReason"))
    if raw_decision_level and decision_level_name not in DECISION_LEVEL_OPTIONS:
        warnings.append("AI returned invalid decisionLevel.name: {}".format(raw_decision_level))
        manual_required = True
        if not manual_reason:
            manual_reason = "事项决策级别不在有效枚举中"
        decision_level_name = ""
    elif not decision_level_name:
        warnings.append("AI did not return valid decisionLevel.name")
        manual_required = True
        if not manual_reason:
            manual_reason = "事项决策级别缺失或无法识别"

    for item in valid_items:
        item.pop("_index", None)
    return {
        "success": True,
        "enabled": True,
        "skipped": False,
        "callSuccess": bool(result.get("callSuccess", True)),
        "parseSuccess": bool(result.get("parseSuccess", True)),
        "decisionItems": valid_items,
        "decisionCategories": valid_items,
        "categoryNames": category_names,
        "primaryCategory": primary_name,
        "primaryItem": primary_name,
        "decisionLevel": decision_level_name,
        "decisionLevelConfidence": normalize_decision_confidence(result.get("decisionLevelConfidence")),
        "decisionLevelReason": normalize_decision_text(result.get("decisionLevelReason")),
        "decisionLevelEvidence": normalize_decision_text(result.get("decisionLevelEvidence")),
        "businessSubstance": normalize_decision_text(result.get("businessSubstance")),
        "financeLabelAllowed": result.get("financeLabelAllowed"),
        "financeLabelReason": normalize_decision_text(result.get("financeLabelReason")),
        "manualReviewRequired": manual_required,
        "manualReviewReason": manual_reason,
        "needManualConfirm": manual_required,
        "summary": normalize_decision_text(result.get("summary")) or summarize_decision_items(valid_items),
        "warnings": unique_strings(warnings),
        "rawPreview": str(result.get("rawPreview") or "")[:500],
        "errorCode": "",
        "errorMessage": "",
    }


def unwrap_decision_item_data(raw: Any) -> Any:
    current = raw
    for _ in range(8):
        if isinstance(current, str):
            parsed = extract_decision_item_json(current)
            if parsed is None:
                return current
            current = parsed
            continue
        if isinstance(current, list):
            return {"decisionItems": current}
        if not isinstance(current, dict):
            return {"decisionItems": [current]}
        if any(key in current for key in (
            "decisionCategories",
            "categoryNames",
            "primaryCategory",
            "decisionLevel",
            "decisionItems",
            "decision_items",
            "items",
            "categories",
            "labels",
            "decisionItem",
            "decision_item",
            "item",
            "category",
        )):
            return current
        moved = False
        for key in ("data", "result", "content", "response", "output"):
            if current.get(key) is not None:
                current = current.get(key)
                moved = True
                break
        if not moved:
            return current
    return current


def extract_decision_item_json(raw_text: str) -> Optional[Any]:
    text = str(raw_text or "").strip()
    if not text:
        return None
    candidates = []
    for match in re.finditer(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE):
        candidates.append(match.group(1).strip())
    candidates.append(text)
    for candidate in candidates:
        parsed = try_parse_json(candidate)
        if parsed is not None:
            return parsed
        parsed = extract_first_json_value(candidate)
        if parsed is not None:
            return parsed
    return None


def extract_first_json_value(text: str) -> Optional[Any]:
    decoder = json.JSONDecoder()
    for index, char in enumerate(str(text or "")):
        if char not in "{[":
            continue
        try:
            value, _end = decoder.raw_decode(str(text)[index:])
            return value
        except json.JSONDecodeError:
            continue
    return None


def extract_decision_item_items_source(data: Any) -> List[Any]:
    if isinstance(data, list):
        return data
    if not isinstance(data, dict):
        return [data]
    category_names = data.get("categoryNames")
    decision_categories = data.get("decisionCategories")
    if isinstance(category_names, list):
        return merge_category_names_with_decision_categories(category_names, decision_categories)
    if category_names is not None:
        return [category_names]
    if isinstance(decision_categories, list):
        return decision_categories
    if decision_categories is not None:
        return [decision_categories]
    for key in ("decisionItems", "decision_items", "items", "categories", "labels"):
        value = data.get(key)
        if isinstance(value, list):
            return value
        if value is not None:
            return [value]
    for key in ("decisionItem", "decision_item", "item", "category", "label", "value"):
        if data.get(key) is not None:
            return [data]
    return []


def merge_category_names_with_decision_categories(category_names: List[Any], decision_categories: Any) -> List[Any]:
    category_detail_by_name: Dict[str, Dict[str, Any]] = {}
    if isinstance(decision_categories, list):
        for item in decision_categories:
            if not isinstance(item, dict):
                continue
            name = normalize_decision_item_name(item.get("name") or item.get("item") or item.get("category"))
            if name and name not in category_detail_by_name:
                category_detail_by_name[name] = item
    merged: List[Any] = []
    for name_value in category_names:
        name = normalize_decision_item_name(name_value)
        detail = dict(category_detail_by_name.get(name) or {})
        if detail:
            detail["name"] = name
            merged.append(detail)
        else:
            merged.append(name_value)
    return merged


def normalize_decision_item_entry(value: Any) -> Dict[str, Any]:
    if isinstance(value, dict):
        item = first_non_empty([
            value.get("name"),
            value.get("item"),
            value.get("decisionItem"),
            value.get("decision_item"),
            value.get("category"),
            value.get("label"),
            value.get("value"),
        ])
        confidence = first_non_empty([
            value.get("confidence"),
            value.get("score"),
            value.get("probability"),
            value.get("confidenceScore"),
            value.get("置信度"),
        ])
        basis = first_non_empty([
            value.get("basis"),
            value.get("reason"),
            value.get("evidence"),
            value.get("rationale"),
            value.get("判断依据"),
        ])
        return {
            "item": normalize_decision_item_name(item),
            "confidence": normalize_decision_confidence(confidence),
            "basis": normalize_decision_text(basis),
            "role": normalize_decision_text(value.get("role")),
        }
    text = normalize_decision_text(value)
    if ":" in text:
        text = text.split(":", 1)[0]
    if "：" in text:
        text = text.split("：", 1)[0]
    return {
        "item": normalize_decision_item_name(text),
        "confidence": 0,
        "basis": "",
    }


def normalize_decision_item_name(value: Any) -> str:
    text = normalize_decision_text(value)
    compact = re.sub(r"[\s\u3000]+", "", text)
    for option in DECISION_ITEM_OPTIONS:
        if compact == re.sub(r"[\s\u3000]+", "", option):
            return option
    return text


def normalize_decision_confidence(value: Any) -> float:
    if value is None or value == "":
        return 0
    try:
        if isinstance(value, str):
            cleaned = re.sub(r"[^0-9.\-]+", "", value)
            score = float(cleaned) if cleaned else 0
        else:
            score = float(value)
    except (TypeError, ValueError):
        return 0
    if score > 1 and score <= 100:
        score = score / 100
    if score < 0:
        return 0
    if score > 1:
        return 1
    return round(score, 4)


def normalize_decision_text(value: Any) -> str:
    if isinstance(value, list):
        parts = []
        for item in value:
            text = normalize_decision_text(item)
            if text:
                parts.append(text)
        return "\n".join(parts).strip()
    if isinstance(value, dict):
        simple = simple_text_value(value)
        if simple:
            value = simple
        else:
            value = json.dumps(value, ensure_ascii=False)
    text = clean_ai_reference_text(value)
    text = re.sub(r"```[A-Za-z0-9_-]*", "", text)
    text = text.replace("```", "")
    text = normalize_plain_text(text)
    return text.strip()


def extract_decision_need_manual_confirm(data: Any) -> bool:
    if not isinstance(data, dict):
        return False
    for key in (
        "manualReviewRequired",
        "needManualConfirm",
        "needManual",
        "manualConfirm",
        "requiresManualReview",
        "是否需人工确认",
    ):
        if key in data:
            return parse_decision_bool(data.get(key))
    return False


def parse_decision_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    return text in ("1", "true", "yes", "on", "y", "是", "需要", "需人工确认")


def extract_decision_summary(data: Any) -> str:
    if not isinstance(data, dict):
        return ""
    return first_non_empty([
        data.get("summary"),
        data.get("businessSubstance"),
        data.get("result"),
        data.get("conclusion"),
        data.get("识别结果"),
        data.get("决策事项识别结果"),
    ])


def extract_primary_decision_category(data: Any) -> str:
    if not isinstance(data, dict):
        return ""
    return first_non_empty([
        data.get("primaryCategory"),
        data.get("primaryItem"),
        data.get("primaryDecisionItem"),
    ])


def extract_decision_business_substance(data: Any) -> str:
    if not isinstance(data, dict):
        return ""
    return first_non_empty([
        data.get("businessSubstance"),
        data.get("businessSummary"),
        data.get("summary"),
    ])


def extract_decision_manual_review_reason(data: Any) -> str:
    if not isinstance(data, dict):
        return ""
    return first_non_empty([
        data.get("manualReviewReason"),
        data.get("needManualReason"),
        data.get("manualConfirmReason"),
        data.get("人工复核原因"),
    ])


def extract_decision_warnings(data: Any) -> List[str]:
    if not isinstance(data, dict):
        return []
    warnings = data.get("warnings")
    if warnings is None:
        warnings = data.get("warning")
    if warnings is None:
        return []
    if not isinstance(warnings, list):
        warnings = [warnings]
    return unique_strings([normalize_decision_text(item) for item in warnings if normalize_decision_text(item)])


def extract_decision_optional_bool(data: Any, key: str) -> Optional[bool]:
    if not isinstance(data, dict) or key not in data:
        return None
    value = data.get(key)
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    if text in ("1", "true", "yes", "on", "y", "是", "允许"):
        return True
    if text in ("0", "false", "no", "off", "n", "否", "不允许"):
        return False
    return None


def extract_decision_level_result(data: Any) -> Dict[str, Any]:
    if not isinstance(data, dict):
        return {"name": "", "confidence": 0, "reason": "", "evidence": ""}
    value = data.get("decisionLevel")
    if isinstance(value, dict):
        return {
            "name": normalize_decision_level_name(value.get("name")),
            "confidence": normalize_decision_confidence(value.get("confidence")),
            "reason": normalize_decision_text(value.get("reason")),
            "evidence": normalize_decision_text(value.get("evidence")),
        }
    return {
        "name": normalize_decision_level_name(first_non_empty([
            value,
            data.get("level"),
            data.get("decision_level"),
            data.get("事项决策级别"),
        ])),
        "confidence": normalize_decision_confidence(data.get("decisionLevelConfidence")),
        "reason": normalize_decision_text(data.get("decisionLevelReason")),
        "evidence": normalize_decision_text(data.get("decisionLevelEvidence")),
    }


def normalize_decision_level_name(value: Any) -> str:
    text = normalize_decision_text(value)
    compact = re.sub(r"[\s\u3000]+", "", text)
    for option in DECISION_LEVEL_OPTIONS:
        if compact == re.sub(r"[\s\u3000]+", "", option):
            return option
    return text


def decision_raw_preview(raw: Any) -> str:
    try:
        if isinstance(raw, str):
            text = raw
        else:
            text = json.dumps(raw, ensure_ascii=False)
    except Exception:
        text = str(raw or "")
    return redact_sensitive_text(text)[:500]


def select_primary_decision_item(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not items:
        return {}
    return sorted(
        items,
        key=lambda item: (float(item.get("confidence") or 0), -int(item.get("_index") or 0)),
        reverse=True,
    )[0]


def summarize_decision_items(items: List[Dict[str, Any]]) -> str:
    values = [str(item.get("item") or "").strip() for item in items if str(item.get("item") or "").strip()]
    if not values:
        return ""
    return "识别决策事项：" + "、".join(values)


def resolve_deap_union_id(payload: Dict[str, Any]) -> str:
    union_id = first_non_empty([
        payload.get("union_id"),
        payload.get("unionId"),
        env_value("DEAP_AI_UNION_ID", ""),
    ])
    if not union_id:
        raise ReviewError("ENV_MISSING", "DEAP_AI_UNION_ID or payload.union_id/unionId is not configured")
    return union_id


def configured_deap_ai_timeout_seconds() -> int:
    value = to_int(env_value("DEAP_AI_TIMEOUT_SECONDS", str(DEAP_AI_TIMEOUT_SECONDS)))
    if value <= 0:
        return DEAP_AI_TIMEOUT_SECONDS
    return max(5, min(value, 300))


def configured_deap_ai_retry_attempts() -> int:
    value = to_int(env_value("DEAP_AI_RETRY_ATTEMPTS", str(DEAP_AI_RETRY_ATTEMPTS)))
    if value <= 0:
        return DEAP_AI_RETRY_ATTEMPTS
    return max(1, min(value, 5))


def configured_deap_ai_parse_attempts() -> int:
    value = to_int(env_value("DEAP_AI_PARSE_ATTEMPTS", str(DEAP_AI_PARSE_ATTEMPTS)))
    if value <= 0:
        return DEAP_AI_PARSE_ATTEMPTS
    return max(1, min(value, 3))


def configured_deap_ai_max_input_chars() -> int:
    value = to_int(env_value("DEAP_AI_MAX_INPUT_CHARS", str(DEAP_AI_MAX_INPUT_CHARS)))
    if value <= 0:
        return DEAP_AI_MAX_INPUT_CHARS
    return max(100, min(value, DEAP_AI_HARD_MAX_INPUT_CHARS))


def configured_deap_ai_max_document_chars() -> int:
    value = to_int(env_value("DEAP_AI_MAX_DOCUMENT_CHARS", str(DEAP_AI_MAX_DOCUMENT_CHARS)))
    if value <= 0:
        return DEAP_AI_MAX_DOCUMENT_CHARS
    return max(1000, min(value, DEAP_AI_MAX_DOCUMENT_CHARS))


def configured_deap_ai_max_chunks() -> int:
    value = to_int(env_value("DEAP_AI_MAX_CHUNKS", str(DEAP_AI_MAX_CHUNKS)))
    if value <= 0:
        return DEAP_AI_MAX_CHUNKS
    return max(1, min(value, DEAP_AI_MAX_CHUNKS))


def configured_deap_ai_chunk_overlap_chars() -> int:
    value = to_int(
        env_value("DEAP_AI_CHUNK_OVERLAP_CHARS", str(DEAP_AI_CHUNK_OVERLAP_CHARS))
    )
    if value < 0:
        return DEAP_AI_CHUNK_OVERLAP_CHARS
    return max(0, min(value, 1200))


def should_retry_deap_ai_status(status_code: int) -> bool:
    return status_code == 429 or status_code >= 500


def should_retry_deap_ai_error(exc: Exception) -> bool:
    if isinstance(exc, ReviewError):
        return bool(getattr(exc, "retryable", False))
    return True


def summarize_http_response(resp: Any) -> str:
    try:
        text = str(resp.text or "").strip()
    except Exception:
        text = ""
    if not text:
        return ""
    text = redact_secret_text(text)
    if len(text) > 300:
        text = text[:300] + "...[truncated]"
    return "; response=" + text


def redact_secret_text(text: str) -> str:
    secret_patterns = [
        r"(?i)(authorization[\"'\s:=]+Bearer\s+)[^\"'\s,}]+",
        r"(?i)(api[_-]?key[\"'\s:=]+)[^\"'\s,}]+",
        r"(?i)(access[_-]?token[\"'\s:=]+)[^\"'\s,}]+",
        r"(?i)(client[_-]?secret[\"'\s:=]+)[^\"'\s,}]+",
        r"(?i)(app[_-]?secret[\"'\s:=]+)[^\"'\s,}]+",
    ]
    redacted = text
    for pattern in secret_patterns:
        redacted = re.sub(pattern, r"\1***", redacted)
    return redacted


def redact_sensitive_text(text: str) -> str:
    redacted = redact_secret_text(str(text or ""))
    for secret_name in (
        "DINGTALK_CLIENT_SECRET",
        "DINGTALK_CLIENT_ID",
        "DINGTALK_NOTIFY_AGENT_ID",
        "DEAP_AI_API_KEY",
        "DEAP_AI_ASSISTANT_ID",
        "DEAP_AI_UNION_ID",
        "YIDA_SYSTEM_TOKEN",
        "YIDA_COOKIE",
        "YIDA_CSRF_TOKEN",
    ):
        secret = os.environ.get(secret_name)
        if secret:
            redacted = redacted.replace(secret, "***")
    return redacted


def get_dingtalk_access_token() -> str:
    client_id = required_env("DINGTALK_CLIENT_ID")
    client_secret = required_env("DINGTALK_CLIENT_SECRET")
    if env_bool("DINGTALK_ORGAPP_TOKEN_ENABLED", True):
        url = env_value("DINGTALK_ORGAPP_TOKEN_URL", "https://oapi.dingtalk.com/gettoken")
        cached = read_cached_dingtalk_access_token(client_id, url)
        if cached:
            record_dingtalk_token_info("orgapp_gettoken", url, client_id, True)
            return cached
        resp = http_get(url, params={"appkey": client_id, "appsecret": client_secret}, timeout_seconds=HTTP_TIMEOUT_SECONDS)
        if resp.status_code < 400:
            data = resp.json()
            if data.get("errcode") in (0, "0", None):
                token = data.get("access_token") or data.get("accessToken")
                if token:
                    record_dingtalk_token_info("orgapp_gettoken", url, client_id, False, data)
                    cache_dingtalk_access_token(client_id, url, token, dingtalk_token_ttl_seconds(data))
                    return token
            if not env_bool("DINGTALK_ORGAPP_TOKEN_FALLBACK_ENABLED", False):
                record_dingtalk_token_info("orgapp_gettoken_failed", url, client_id, False, data)
                raise ReviewError("DINGTALK_TOKEN_FAILED", "gettoken returned error{}".format(response_body_suffix(resp)))
        elif not env_bool("DINGTALK_ORGAPP_TOKEN_FALLBACK_ENABLED", False):
            record_dingtalk_token_info("orgapp_gettoken_failed", url, client_id, False, {
                "statusCode": resp.status_code,
            })
            raise ReviewError("DINGTALK_TOKEN_FAILED", "gettoken HTTP {}{}".format(resp.status_code, response_body_suffix(resp)))

    url = "https://api.dingtalk.com/v1.0/oauth2/accessToken"
    cached = read_cached_dingtalk_access_token(client_id, url)
    if cached:
        record_dingtalk_token_info("oauth2_accessToken", url, client_id, True)
        return cached
    candidates = [
        {"appKey": client_id, "appSecret": client_secret},
        {"clientId": client_id, "clientSecret": client_secret},
    ]
    for body in candidates:
        resp = http_post(url, json_body=body, timeout_seconds=HTTP_TIMEOUT_SECONDS)
        if resp.status_code >= 400:
            continue
        data = resp.json()
        token = data.get("accessToken") or data.get("access_token")
        if token:
            record_dingtalk_token_info("oauth2_accessToken", url, client_id, False, data)
            cache_dingtalk_access_token(client_id, url, token, dingtalk_token_ttl_seconds(data))
            return token
    raise ReviewError("DINGTALK_TOKEN_FAILED", "Failed to get DingTalk access token")


def record_dingtalk_token_info(source: str, url: str, client_id: str, cached: bool, data: Optional[Dict[str, Any]] = None) -> None:
    DINGTALK_ACCESS_TOKEN_LAST_INFO.clear()
    DINGTALK_ACCESS_TOKEN_LAST_INFO.update({
        "source": source,
        "url": url,
        "cached": cached,
        "appKey": mask_identifier(client_id),
        "ttlSeconds": dingtalk_token_ttl_seconds(data or {}) if data else None,
    })


def dingtalk_token_debug_info() -> Dict[str, Any]:
    return dict(DINGTALK_ACCESS_TOKEN_LAST_INFO)


def mask_identifier(value: str) -> str:
    text = str(value or "")
    if len(text) <= 8:
        return "***"
    return text[:4] + "***" + text[-4:]


def read_cached_dingtalk_access_token(client_id: str, source: str) -> str:
    key = (client_id, source)
    now = time.time()
    with DINGTALK_ACCESS_TOKEN_CACHE_LOCK:
        item = DINGTALK_ACCESS_TOKEN_CACHE.get(key) or {}
        token = str(item.get("token") or "")
        expires_at = float(item.get("expiresAt") or 0)
        if token and expires_at > now:
            return token
    return ""


def cache_dingtalk_access_token(client_id: str, source: str, token: str, ttl_seconds: int) -> None:
    if not token:
        return
    skew = to_int(env_value("DINGTALK_TOKEN_CACHE_SKEW_SECONDS", "300"))
    if skew < 0:
        skew = 0
    ttl = ttl_seconds - skew
    if ttl < 60:
        ttl = min(max(ttl_seconds, 1), 60)
    with DINGTALK_ACCESS_TOKEN_CACHE_LOCK:
        DINGTALK_ACCESS_TOKEN_CACHE[(client_id, source)] = {
            "token": token,
            "expiresAt": time.time() + ttl,
        }


def dingtalk_token_ttl_seconds(data: Dict[str, Any]) -> int:
    for key in ("expires_in", "expireIn", "expiresIn", "expire"):
        value = to_int(data.get(key))
        if value > 0:
            return value
    return 7200


def read_deap_ai_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if not isinstance(value, dict):
        return ""

    output = value.get("output")
    if isinstance(output, list):
        preferred = []
        fallback = []
        for item in output:
            if not isinstance(item, dict):
                continue
            role = str(item.get("role") or "").strip()
            text = read_deap_output_item_text(item)
            if not text:
                continue
            if role == "assistant":
                preferred.append(text)
            else:
                fallback.append(text)
        return select_deap_text_candidate(preferred or fallback)
    return read_deap_output_item_text(value)


def read_deap_output_item_text(item: Dict[str, Any]) -> str:
    content = item.get("content")
    if isinstance(content, dict):
        content = [content]
    if not isinstance(content, list):
        return ""
    preferred = []
    fallback = []
    for part in content:
        if not isinstance(part, dict):
            continue
        text = str(part.get("text") or "").strip()
        if not text:
            continue
        if str(part.get("type") or "").strip() == "output_text":
            preferred.append(text)
        else:
            fallback.append(text)
    return select_deap_text_candidate(preferred or fallback)


def select_deap_text_candidate(values: List[str]) -> str:
    candidates = [str(value or "").strip() for value in values if str(value or "").strip()]
    if not candidates:
        return ""
    json_candidates = []
    for candidate in candidates:
        json_text = extract_complete_ai_review_json_text(candidate)
        if json_text is None:
            continue
        json_candidates.append(candidate)
        try:
            json.loads(json_text)
            return candidate
        except json.JSONDecodeError:
            try:
                json.loads(json_text, strict=False)
                return candidate
            except json.JSONDecodeError:
                pass
    joined = "\n".join(candidates).strip()
    json_text = extract_complete_ai_review_json_text(joined)
    if json_text is not None:
        try:
            json.loads(json_text)
            return joined
        except json.JSONDecodeError:
            try:
                json.loads(json_text, strict=False)
                return joined
            except json.JSONDecodeError:
                pass
    if json_candidates:
        return max(json_candidates, key=len)
    return max(candidates, key=len)


def try_parse_json(value: str) -> Optional[Any]:
    text = value.strip()
    if not (text.startswith("{") or text.startswith("[")):
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def parse_ai_review_json_prefix_sequence(text: str) -> Optional[Dict[str, Any]]:
    value = str(text or "")
    decoder = json.JSONDecoder(strict=False)
    decoded_values: List[Any] = []
    position = 0
    trailing = ""
    while position < len(value):
        while position < len(value) and value[position].isspace():
            position += 1
        if position >= len(value):
            break
        try:
            decoded, end_position = decoder.raw_decode(value, position)
        except json.JSONDecodeError:
            trailing = value[position:]
            break
        decoded_values.append(decoded)
        position = end_position

    valid_results: List[Tuple[int, Dict[str, Any]]] = []
    for index, decoded in enumerate(decoded_values):
        parsed = parse_ai_review_json(decoded)
        if parsed.get("parseSuccess"):
            valid_results.append((index, parsed))
    if not valid_results:
        return None

    selected_index, selected = valid_results[-1]
    selected["jsonDecodedObjectCount"] = len(decoded_values)
    selected["jsonSelectedObjectIndex"] = selected_index
    selected["jsonMultipleObjects"] = len(decoded_values) > 1
    selected["jsonTrailingContentIgnored"] = bool(trailing.strip())
    selected["jsonTrailingChars"] = len(trailing)
    return selected


def parse_ai_review_text(raw_text: str) -> Dict[str, Any]:
    text = normalize_text(raw_text).lstrip("\ufeff").strip()
    if not text:
        return {"parseSuccess": False, "errorMessage": "AI返回为空"}

    json_text = extract_complete_ai_review_json_text(text)
    if json_text is not None:
        try:
            json_value = json.loads(json_text)
        except json.JSONDecodeError as exc:
            try:
                json_value = json.loads(json_text, strict=False)
            except json.JSONDecodeError:
                sequence_parsed = parse_ai_review_json_prefix_sequence(json_text)
                if sequence_parsed is not None:
                    sequence_parsed["jsonRelaxedControlChars"] = (
                        str(getattr(exc, "msg", "") or "") == "Invalid control character at"
                    )
                    return sequence_parsed
                diagnostics = build_json_decode_diagnostics(json_text, exc)
                return {
                    "parseSuccess": False,
                    "errorCode": "AI_JSON_INVALID",
                    "errorMessage": (
                        "AI返回的JSON疑似被截断"
                        if diagnostics["jsonLikelyTruncated"]
                        else "AI返回的JSON语法不合法"
                    ),
                    "parseProtocol": "json-invalid",
                    **diagnostics,
                }
            parsed = parse_ai_review_json(json_value)
            parsed["jsonRelaxedControlChars"] = True
            return parsed
        parsed = parse_ai_review_json(json_value)
        parsed["jsonRelaxedControlChars"] = False
        return parsed

    return parse_ai_review_legacy_text(text)


def build_json_decode_diagnostics(text: str, exc: json.JSONDecodeError) -> Dict[str, Any]:
    value = str(text or "")
    return {
        "jsonErrorMessage": str(getattr(exc, "msg", "") or "JSON decode failed")[:200],
        "jsonErrorLine": max(1, to_int(getattr(exc, "lineno", 1))),
        "jsonErrorColumn": max(1, to_int(getattr(exc, "colno", 1))),
        "jsonErrorPosition": max(0, to_int(getattr(exc, "pos", 0))),
        "jsonResponseChars": len(value),
        "jsonLikelyTruncated": json_structure_is_unclosed(value),
    }


def json_structure_is_unclosed(text: str) -> bool:
    stack: List[str] = []
    in_string = False
    escaped = False
    pairs = {"}": "{", "]": "["}
    for char in str(text or ""):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char in ("{", "["):
            stack.append(char)
        elif char in ("}", "]"):
            if not stack or stack[-1] != pairs[char]:
                return False
            stack.pop()
    return in_string or bool(stack)


def extract_complete_ai_review_json_text(text: str) -> Optional[str]:
    normalized = str(text or "").lstrip("\ufeff").strip()
    fenced = re.fullmatch(
        r"```json[ \t]*\r?\n(?P<body>[\s\S]*?)\r?\n```",
        normalized,
        flags=re.IGNORECASE,
    )
    if fenced:
        return fenced.group("body").strip()
    if normalized.startswith(("{", "[")):
        return normalized
    return None


def parse_ai_review_json(value: Any) -> Dict[str, Any]:
    if not isinstance(value, dict):
        return {
            "parseSuccess": False,
            "errorCode": "AI_JSON_ROOT_INVALID",
            "errorMessage": "AI返回的JSON根节点必须是对象",
            "parseProtocol": "json-invalid",
        }

    schema_version = value.get("schemaVersion")
    if schema_version not in (None, "", AI_REVIEW_SCHEMA_VERSION):
        return {
            "parseSuccess": False,
            "errorCode": "AI_JSON_SCHEMA_VERSION_UNSUPPORTED",
            "errorMessage": "AI返回的JSON schemaVersion不受支持",
            "parseProtocol": "json-invalid",
        }
    if "details" not in value or not isinstance(value.get("details"), list):
        return {
            "parseSuccess": False,
            "errorCode": "AI_JSON_DETAILS_INVALID",
            "errorMessage": "AI返回的JSON必须包含details数组",
            "parseProtocol": "json-invalid",
        }

    model_counts = declared_risk_counts_from_json(value)
    parser_diagnostics: Dict[str, Any] = {
        "schemaVersionMissing": schema_version in (None, ""),
        "droppedDetailReasons": {},
    }
    return finalize_ai_review_parse(
        document_summary=value.get("documentSummary"),
        model_conclusion=value.get("reviewConclusion"),
        model_counts=model_counts,
        raw_details=value.get("details") or [],
        parse_protocol="json-v1",
        parser_diagnostics=parser_diagnostics,
    )


def declared_risk_counts_from_json(value: Dict[str, Any]) -> Dict[str, int]:
    stats = value.get("riskStats")
    stats = stats if isinstance(stats, dict) else {}
    return {
        "red": to_int(value.get("redCount", stats.get("red"))),
        "yellow": to_int(value.get("yellowCount", stats.get("yellow"))),
        "blue": to_int(value.get("blueCount", stats.get("blue"))),
    }


def parse_ai_review_legacy_text(text: str) -> Dict[str, Any]:
    conclusion_section = get_section(text, "审查结论", ["风险摘要", "风险统计", "审查明细"])
    document_summary_section = get_section(text, "正文摘要", ["审查结论", "风险摘要", "风险统计", "审查明细"])
    summary_section = get_section(text, "风险摘要", ["风险统计", "审查明细"])
    stats_section = get_section(text, "风险统计", ["审查明细"])
    detail_section = get_section(text, "审查明细", [])

    if conclusion_section is None or summary_section is None or stats_section is None or detail_section is None:
        return {"parseSuccess": False, "errorMessage": "AI返回格式不完整"}

    conclusion = normalize_conclusion(first_non_empty_line(conclusion_section))
    if not conclusion:
        return {"parseSuccess": False, "errorMessage": "审查结论无法识别"}

    red_from_ai = parse_count(stats_section, "红色风险")
    yellow_from_ai = parse_count(stats_section, "黄色预警")
    blue_from_ai = parse_count(stats_section, "蓝色提示")
    if red_from_ai is None or yellow_from_ai is None or blue_from_ai is None:
        return {"parseSuccess": False, "errorMessage": "风险统计缺失"}

    parser_diagnostics: Dict[str, Any] = {"droppedDetailReasons": {}}
    raw_details = parse_details(detail_section, parser_diagnostics)
    return finalize_ai_review_parse(
        document_summary=document_summary_section,
        model_conclusion=conclusion,
        model_counts={
            "red": red_from_ai,
            "yellow": yellow_from_ai,
            "blue": blue_from_ai,
        },
        raw_details=raw_details,
        parse_protocol="legacy-text",
        parser_diagnostics=parser_diagnostics,
    )


def finalize_ai_review_parse(
    document_summary: Any,
    model_conclusion: Any,
    model_counts: Dict[str, int],
    raw_details: List[Any],
    parse_protocol: str,
    parser_diagnostics: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    diagnostics = dict(parser_diagnostics or {})
    normalized_details, detail_diagnostics = normalize_ai_review_details(raw_details)
    dropped_reasons = dict(diagnostics.get("droppedDetailReasons") or {})
    for reason, count in (detail_diagnostics.get("droppedDetailReasons") or {}).items():
        dropped_reasons[reason] = to_int(dropped_reasons.get(reason)) + to_int(count)
    details = normalizeReviewDetails(sanitize_details(normalized_details))
    counts = count_risks(details)
    suppressed_detail_count = to_int(detail_diagnostics.get("suppressedReviewDetailsCount"))
    invalid_detail_count = max(0, len(raw_details) - len(details) - suppressed_detail_count)
    declared = {
        "red": to_int((model_counts or {}).get("red")),
        "yellow": to_int((model_counts or {}).get("yellow")),
        "blue": to_int((model_counts or {}).get("blue")),
    }
    declared_total = declared["red"] + declared["yellow"] + declared["blue"]
    normalized_model_conclusion = normalize_conclusion(model_conclusion)
    if raw_details:
        risk_signal = invalid_detail_count > 0
    else:
        risk_signal = declared_total > 0 or normalized_model_conclusion in (
            "待确认",
            "建议退回修改",
        )
    all_details_dropped_with_risk = not details and risk_signal
    conclusion = derive_review_conclusion(counts, all_details_dropped_with_risk)
    result = {
        "parseSuccess": True,
        "parseProtocol": parse_protocol,
        "reviewConclusion": conclusion,
        "documentSummary": normalize_document_summary(document_summary) if isinstance(document_summary, str) else "",
        "riskSummary": build_authoritative_risk_summary(details, counts, all_details_dropped_with_risk),
        "redCount": counts["red"],
        "yellowCount": counts["yellow"],
        "blueCount": counts["blue"],
        "modelDeclaredRiskCounts": declared,
        "modelDeclaredConclusion": normalized_model_conclusion,
        "riskStatsText": buildRiskStatsText({
            "redCount": counts["red"],
            "yellowCount": counts["yellow"],
            "blueCount": counts["blue"],
        }),
        "details": details,
        "rawReviewDetailsCount": len(raw_details),
        "normalizedReviewDetailsCount": len(details),
        "aiRiskDetailCount": len(details),
        "droppedReviewDetailsCount": max(0, len(raw_details) - len(details)),
        "suppressedReviewDetailsCount": suppressed_detail_count,
        "defaultedDetailFieldCount": detail_diagnostics.get("defaultedDetailFieldCount", 0),
        "droppedDetailReasons": dropped_reasons,
        "modelStatsConflict": declared != counts,
        "schemaVersionMissing": bool(diagnostics.get("schemaVersionMissing")),
        "allDetailsDroppedWithRiskSignal": all_details_dropped_with_risk,
        "subTableHiddenWhenEmpty": len(details) <= 0,
    }
    return result


def normalize_ai_review_details(raw_details: List[Any]) -> Tuple[List[Dict[str, str]], Dict[str, Any]]:
    normalized: List[Dict[str, str]] = []
    dropped_reasons: Dict[str, int] = {}
    defaulted_count = 0
    suppressed_count = 0

    def drop(reason: str) -> None:
        dropped_reasons[reason] = dropped_reasons.get(reason, 0) + 1

    for item in raw_details:
        if not isinstance(item, dict):
            drop("nonObject")
            continue
        if not review_detail_has_business_content(item):
            drop("emptyObject")
            continue
        issue_title = clean_ai_reference_text(item.get("issueTitle")).strip()
        description = clean_detail_output_text(item.get("description")).strip()
        risk_level = canonicalRiskLevel(item.get("riskLevel"))
        if not issue_title:
            drop("missingIssueTitle")
            continue
        if risk_level not in CANONICAL_RISK_LEVELS:
            drop("invalidRiskLevel")
            continue
        if not description:
            drop("missingDescription")
            continue

        detail = {
            "issueTitle": issue_title,
            "riskLevel": risk_level,
            "rule": item.get("rule"),
            "location": item.get("location"),
            "originalSnippet": item.get("originalSnippet"),
            "description": description,
            "suggestion": item.get("suggestion"),
            "handleType": item.get("handleType"),
        }
        defaults = {
            "rule": "AI未返回对应规则",
            "location": "正文",
            "originalSnippet": "",
            "suggestion": "请人工复核并完善",
            "handleType": default_handle_type_for_risk(risk_level),
        }
        for key, default_value in defaults.items():
            if not str(detail.get(key) or "").strip():
                detail[key] = default_value
                defaulted_count += 1
        normalized_detail = normalize_detail_defaults([detail])[0]
        suppression_reason = review_detail_suppression_reason(normalized_detail)
        if suppression_reason:
            drop(suppression_reason)
            suppressed_count += 1
            continue
        normalized.append(normalized_detail)

    return normalized, {
        "defaultedDetailFieldCount": defaulted_count,
        "suppressedReviewDetailsCount": suppressed_count,
        "droppedDetailReasons": dropped_reasons,
    }


def review_detail_suppression_reason(item: Any) -> str:
    if not isinstance(item, dict):
        return ""
    if normalize_handle_type(item.get("handleType")) == "可忽略":
        return "ignoredHandleType"
    if external_verification_unavailable(item):
        return "externalVerificationUnavailable"
    return ""


def external_verification_unavailable(item: Dict[str, Any]) -> bool:
    text = " ".join(
        clean_ai_reference_text(item.get(key))
        for key in (
            "issueTitle",
            "rule",
            "location",
            "originalSnippet",
            "description",
            "suggestion",
        )
        if clean_ai_reference_text(item.get(key))
    )
    if not text:
        return False
    external_scope_markers = (
        "K4",
        "外部单位",
        "外部供应商",
        "供应商",
        "单位名称",
        "企业名称",
        "公司名称",
        "工商登记",
        "工商注册",
        "联网核验",
        "权威渠道",
        "官方渠道",
    )
    if not any(marker in text for marker in external_scope_markers):
        return False

    authoritative_mismatch_patterns = (
        r"(?:工商登记|工商注册|官方信息|权威渠道|核验结果|查询结果)"
        r".{0,30}(?:显示|表明|确认).{0,30}(?:不一致|有误|错误|应为)",
        r"(?:经|根据).{0,8}(?:联网|工商|官方|权威).{0,20}"
        r"(?:核验|查询|验证).{0,30}(?:不一致|有误|错误|应为)",
        r"与.{0,20}(?:工商登记|官方名称|登记名称).{0,20}(?:不一致|有误|错误)",
    )
    if any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in authoritative_mismatch_patterns):
        return False

    unavailable_patterns = (
        r"(?:尚未|暂未|未能|无法|不能|没有|无|未).{0,16}"
        r"(?:联网|工商|官方|权威渠道|外部渠道)?.{0,8}"
        r"(?:核验|校验|查询|检索|验证).{0,10}(?:结果|结论|信息|证据)?",
        r"(?:需|需要|待|建议).{0,16}(?:联网|工商|官方|权威渠道|外部渠道)"
        r".{0,16}(?:核验|校验|查询|检索|确认|验证)",
        r"(?:核验|校验|查询|检索|验证).{0,8}(?:失败|未果|无结果|没有结果)",
        r"(?:当前|现有|本次).{0,12}(?:信息|材料|条件|结果)"
        r".{0,12}(?:不足|缺失|无法).{0,12}(?:核验|确认|判断)",
    )
    return any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in unavailable_patterns)


def derive_review_conclusion(counts: Dict[str, int], force_manual_review: bool = False) -> str:
    if to_int(counts.get("red")) > 0:
        return "建议退回修改"
    if to_int(counts.get("yellow")) > 0 or force_manual_review:
        return "待确认"
    return "通过"


def build_authoritative_risk_summary(
    details: List[Dict[str, Any]],
    counts: Dict[str, int],
    all_details_dropped_with_risk: bool = False,
) -> str:
    if not details:
        return FILTERED_RISK_SUMMARY if all_details_dropped_with_risk else NO_RISK_SUMMARY
    titles = [
        clean_ai_reference_text(item.get("issueTitle")).strip()
        for item in details[:3]
        if clean_ai_reference_text(item.get("issueTitle")).strip()
    ]
    title_text = "；".join(titles)
    if len(details) > 3:
        title_text += "等"
    return (
        "共发现{}项风险问题，其中红色风险{}项、黄色预警{}项、蓝色提示{}项；主要问题：{}。"
        .format(
            len(details),
            to_int(counts.get("red")),
            to_int(counts.get("yellow")),
            to_int(counts.get("blue")),
            title_text,
        )
    )


DOCUMENT_SUMMARY_EDGE_CHARS = " \t\r\n\"'“”‘’`*_#~·•●○◆◇■□▲△▶▷►>|\\/+=-—–,，、;；:：!！?？()（）[]【】{}《》<>"
DOCUMENT_SUMMARY_TRAILING_CHARS = " \t\r\n\"'“”‘’`*_#~·•●○◆◇■□▲△▶▷►>|\\/+=-—–,，、;；:：!！?？()（）[]【】{}《》<>"
DOCUMENT_SUMMARY_EMOJI_PATTERN = "[\U0001F300-\U0001FAFF\u2600-\u27BF]"
DOCUMENT_SUMMARY_SECTION_LABELS = ("审查结论", "正文摘要", "风险摘要", "风险统计", "审查明细")
DOCUMENT_SUMMARY_SECTION_PATTERN = r"(?:{})".format("|".join(DOCUMENT_SUMMARY_SECTION_LABELS))
DOCUMENT_SUMMARY_MAX_CHARS = 100


def normalize_document_summary(value: Any) -> str:
    text = clean_document_summary_text(value)
    if len(text) > DOCUMENT_SUMMARY_MAX_CHARS:
        text = trim_document_summary_tail_noise(text[:DOCUMENT_SUMMARY_MAX_CHARS])
    return text


def clean_document_summary_text(value: Any) -> str:
    text = clean_ai_reference_text(value)
    text = re.sub(r"```[A-Za-z0-9_-]*", "", text)
    text = text.replace("```", "")
    text = re.sub(r"\*\*\s*([^*]+?)\s*\*\*", r"\1", text)
    text = re.sub(r"__\s*([^_]+?)\s*__", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = normalize_plain_text(text)
    text = re.sub(r"\n+", "，", text)
    text = re.sub(DOCUMENT_SUMMARY_EMOJI_PATTERN, "", text)
    text = re.sub(r"[\u200b-\u200f\ufeff\ufe0f]", "", text)
    text = re.sub(r"[#*_`~|<>\\]+", "", text)
    text = re.sub(r"\s*([，,。；;：:、！？!?])\s*", r"\1", text)
    text = remove_document_summary_section_noise(text)
    text = remove_document_summary_prefix_noise(text)
    text = strip_document_summary_wrappers(text)
    text = re.sub(r"[，,]{2,}", "，", text)
    text = re.sub(r"[。]{2,}", "。", text)
    text = re.sub(r"[；;]{2,}", "；", text)
    text = re.sub(r"[：:]{2,}", "：", text)
    text = trim_document_summary_tail_noise(text)
    if not re.search(r"[0-9A-Za-z\u4e00-\u9fff]", text):
        return ""
    return text


def remove_document_summary_section_noise(value: str) -> str:
    text = str(value or "")
    text = re.split(
        r"[\s，,、；;。]*【\s*" + DOCUMENT_SUMMARY_SECTION_PATTERN + r"\s*】",
        text,
        maxsplit=1,
    )[0]
    return trim_document_summary_tail_noise(text)


def trim_document_summary_tail_noise(value: str) -> str:
    text = str(value or "").strip()
    text = re.sub(
        r"[\s，,、；;。]*【\s*" + DOCUMENT_SUMMARY_SECTION_PATTERN + r"(?:\s*】.*)?$",
        "",
        text,
    )
    text = re.sub(r"[\s，,、；;。]*【[^】]*$", "", text)
    text = re.sub(r"[\s，,、；;。]*[【\[]\s*(?:审|风|正|摘)[^】\]]*$", "", text)
    return text.rstrip(DOCUMENT_SUMMARY_TRAILING_CHARS)


def remove_document_summary_prefix_noise(value: str) -> str:
    text = str(value or "").strip()
    for _ in range(5):
        previous = text
        text = re.sub(r"^\s*(?:[-+·•●○]+|\d+[\.、．)]|[一二三四五六七八九十]+[\.、．)])\s*", "", text)
        text = re.sub(
            r"^\s*(?:【\s*)?(?:正文摘要|摘要|公文摘要|生成摘要)(?:\s*】)?\s*[：:\-—–]*\s*",
            "",
            text,
        )
        text = text.strip(DOCUMENT_SUMMARY_EDGE_CHARS)
        if text == previous:
            break
    return text


def strip_document_summary_wrappers(value: str) -> str:
    text = str(value or "").strip()
    wrapper_pairs = (
        ("【", "】"),
        ("《", "》"),
        ("“", "”"),
        ("‘", "’"),
        ("「", "」"),
        ("『", "』"),
        ("(", ")"),
        ("（", "）"),
        ("[", "]"),
        ("{", "}"),
        ("\"", "\""),
        ("'", "'"),
    )
    changed = True
    while changed:
        changed = False
        for left, right in wrapper_pairs:
            if text.startswith(left) and text.endswith(right):
                inner = text[len(left): len(text) - len(right)].strip()
                if inner:
                    text = inner
                    changed = True
    text = re.sub(r"^[【《“‘「『(\（\[{]+", "", text)
    text = re.sub(r"[】》”’」』)\）\]}]+(?=\s*[。！？!?]?$)", "", text)
    return text.strip(DOCUMENT_SUMMARY_EDGE_CHARS)


def normalize_text(value: Any) -> str:
    return str(value or "").replace("\r", "").strip()


META_ANALYSIS_PREFIX_PATTERN = re.compile(
    r"^(?:[（(]\s*)?(?:"
    r"重新审视|重新检查|重新核查|再次核查|"
    r"让我们|"
    r"(?:那|那么)?是否还有|(?:那|那么)?是否有其他|"
    r"经查|思考(?:过程)?|推理(?:过程)?|分析过程|"
    r"自我修正|修正|更正|注(?:释)?|再看|"
    r"我需要|我们需要"
    r")",
    flags=re.IGNORECASE,
)


def normalize_meta_analysis_candidate(value: Any) -> str:
    text = normalize_text(value)
    text = re.sub(r"^[>\-\*\s]+", "", text)
    text = re.sub(r"^\d+[\.、]\s*", "", text)
    text = re.sub(r"^\*{1,2}\s*", "", text)
    return text.strip()


def is_meta_analysis_line(value: Any) -> bool:
    return bool(META_ANALYSIS_PREFIX_PATTERN.match(normalize_meta_analysis_candidate(value)))


def strip_inline_meta_analysis_tail(value: Any) -> str:
    text = normalize_text(value)
    if not text:
        return ""
    if is_meta_analysis_line(text):
        return ""
    for match in re.finditer(r"[\n。！？!?；;]", text):
        candidate = text[match.end():].lstrip()
        if is_meta_analysis_line(candidate):
            return text[:match.end()].strip()
    return text


def clean_detail_output_text(value: Any) -> str:
    text = clean_ai_reference_text(value)
    if not text:
        return ""
    cleaned_lines = []
    for line in text.splitlines():
        if is_meta_analysis_line(line):
            continue
        cleaned = strip_inline_meta_analysis_tail(line)
        if cleaned:
            cleaned_lines.append(cleaned)
    return "\n".join(cleaned_lines).strip()


AI_REFERENCE_LABELS = (
    "引用文档",
    "引用来源",
    "文档引用",
    "文件引用",
    "参考来源",
    "参考文档",
    "参考资料",
    "资料来源",
    "来源",
    "citation",
    "citations",
    "source",
    "sources",
    "reference",
    "references",
)


def clean_ai_reference_text(value: Any) -> str:
    text = normalize_text(value)
    if not text:
        return ""
    cleaned_lines: List[str] = []
    lines = text.split("\n")
    index = 0
    while index < len(lines):
        raw_line = lines[index]
        line = raw_line.strip()
        if not line:
            if cleaned_lines and cleaned_lines[-1]:
                cleaned_lines.append("")
            index += 1
            continue
        reference_end = ai_reference_block_end_index(lines, index)
        if reference_end is not None:
            index = reference_end
            continue
        line = remove_inline_ai_reference_text(line).strip()
        if line:
            cleaned_lines.append(line)
        index += 1
    cleaned = "\n".join(cleaned_lines).strip()
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned


NO_RED_RISK_PHRASES = (
    "无红色风险",
    "未发现红色风险",
    "没有红色风险",
    "不存在红色风险",
    "0项红色风险",
    "零项红色风险",
    "红色风险0项",
    "红色风险：0项",
    "红色风险:0项",
)


def normalize_risk_summary_for_counts(value: Any, counts: Dict[str, int]) -> str:
    text = clean_ai_reference_text(value)
    if not text or counts.get("red", 0) > 0:
        return text
    normalized = neutralize_red_risk_summary_terms(text)
    if normalized != text and counts.get("yellow", 0) == 0 and counts.get("blue", 0) == 0:
        return "未发现明显风险。"
    return normalized


def neutralize_red_risk_summary_terms(text: str) -> str:
    protected, placeholders = protect_no_red_risk_phrases(text)
    protected = re.sub(r"存在\s*红色风险\s*[：:]", "存在提示事项：", protected)
    protected = re.sub(r"存在\s*红色风险", "存在提示事项", protected)
    protected = re.sub(r"红色风险\s*[：:]", "风险提示：", protected)
    protected = protected.replace("红色风险", "风险提示")
    for placeholder, phrase in placeholders:
        protected = protected.replace(placeholder, phrase)
    return protected


def protect_no_red_risk_phrases(text: str) -> Tuple[str, List[Tuple[str, str]]]:
    protected = str(text or "")
    placeholders: List[Tuple[str, str]] = []
    for phrase in NO_RED_RISK_PHRASES:
        while phrase in protected:
            placeholder = "__NO_RED_RISK_{}__".format(len(placeholders))
            protected = protected.replace(phrase, placeholder, 1)
            placeholders.append((placeholder, phrase))
    return protected, placeholders


def ai_reference_block_end_index(lines: List[str], start: int) -> Optional[int]:
    line = str(lines[start] if start < len(lines) else "").strip()
    if not line:
        return None
    if is_ai_reference_line(line) or is_ai_reference_url_line(line):
        return consume_ai_reference_url_block(lines, start)
    if is_ai_reference_title_line(line):
        if ai_reference_title_has_nearby_url(lines, start):
            return consume_ai_reference_url_block(lines, start)
        if is_standalone_ai_reference_title(line):
            return start + 1
    return None


def consume_ai_reference_url_block(lines: List[str], start: int) -> int:
    index = start
    seen_url = False
    while index < len(lines):
        line = str(lines[index] or "").strip()
        if not line:
            if seen_url:
                return index + 1
            index += 1
            continue
        if is_ai_reference_line(line):
            index += 1
            continue
        if is_ai_reference_url_line(line):
            seen_url = True
            index += 1
            continue
        if is_ai_reference_title_line(line):
            if seen_url and index != start:
                break
            index += 1
            continue
        if not seen_url and is_ai_reference_title_continuation_line(line):
            index += 1
            continue
        if seen_url and is_ai_reference_url_continuation_line(line):
            index += 1
            continue
        break
    return index


def ai_reference_title_has_nearby_url(lines: List[str], start: int) -> bool:
    for offset in range(1, 7):
        index = start + offset
        if index >= len(lines):
            return False
        line = str(lines[index] or "").strip()
        if not line:
            continue
        if is_ai_reference_url_line(line):
            return True
        if is_ai_reference_title_continuation_line(line):
            continue
        if is_ai_reference_title_line(line):
            continue
        return False
    return False


def is_ai_reference_line(line: str) -> bool:
    text = re.sub(r"\*\*\s*([^*]+?)\s*\*\*", r"\1", str(line or "")).strip()
    text = re.sub(r"^[>\-\*\s\d\.、]+", "", text).strip()
    label_pattern = "|".join(re.escape(label) for label in AI_REFERENCE_LABELS)
    text = re.sub(
        r"^[【\[]\s*((?:{})(?:\s*\d+)?)\s*[】\]]\s*".format(label_pattern),
        r"\1:",
        text,
        flags=re.IGNORECASE,
    )
    text = text.strip("【】[]()（）")
    return bool(re.match(r"^(?:{})(?:\s*\d+)?(?:\s*[：:].*|\s*$)".format(label_pattern), text, re.IGNORECASE))


def is_ai_reference_title_line(line: str) -> bool:
    text = re.sub(r"\*\*\s*([^*]+?)\s*\*\*", r"\1", str(line or "")).strip()
    text = re.sub(r"^[>\-\*\s]*\d+[\.、]\s*", "", text).strip()
    return bool(re.match(r"^\[[^\]]*\]?$", text))


def is_standalone_ai_reference_title(line: str) -> bool:
    text = re.sub(r"\*\*\s*([^*]+?)\s*\*\*", r"\1", str(line or "")).strip()
    return any(token in text for token in ("审查标准", "规则知识", "引用", "参考", "来源", "文档", "附件"))


def is_ai_reference_title_continuation_line(line: str) -> bool:
    text = str(line or "").strip()
    if not text or "：" in text or ":" in text:
        return False
    if is_ai_reference_url_line(text):
        return True
    return bool(re.match(r"^[^\[\]]{1,80}\]$", text))


def is_ai_reference_url_line(line: str) -> bool:
    text = str(line or "").strip()
    return bool(re.search(r"https?://|alidocs\.dingtalk\.com|dingtalk\.com/i/|/nodes/", text, re.IGNORECASE))


def is_ai_reference_url_continuation_line(line: str) -> bool:
    text = str(line or "").strip()
    if not text or re.search(r"[\u4e00-\u9fff]", text):
        return False
    compact = text.strip("()（）")
    if not compact:
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+", compact))


def remove_inline_ai_reference_text(line: str) -> str:
    text = str(line or "")
    label_pattern = "|".join(re.escape(label) for label in AI_REFERENCE_LABELS)
    text = re.sub(r"\s*\[[^\]]+\]\(\s*https?://[^)]*\)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*[（(]\s*https?://[^）)\s]+[）)]?", "", text, flags=re.IGNORECASE)
    text = re.sub(
        r"\s*[\[【(（]\s*(?:{})(?:\s*\d+)?\s*[：:][^\]】)）]*[\]】)）]".format(label_pattern),
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\s*(?:{})(?:\s*\d+)?\s*[：:].*$".format(label_pattern),
        "",
        text,
        flags=re.IGNORECASE,
    )
    return text


def get_section(text: str, name: str, next_names: List[str]) -> Optional[str]:
    marker = "【{}】".format(name)
    start = text.find(marker)
    if start < 0:
        return None
    start += len(marker)
    end = len(text)
    for next_name in next_names:
        next_marker = "【{}】".format(next_name)
        next_index = text.find(next_marker, start)
        if 0 <= next_index < end:
            end = next_index
    return text[start:end].strip()


def first_non_empty_line(section: str) -> str:
    for line in str(section or "").split("\n"):
        stripped = line.strip()
        if stripped:
            return stripped
    return ""


def normalize_conclusion(value: Any) -> str:
    text = str(value or "").strip()
    if "建议退回修改" in text:
        return "建议退回修改"
    if "待确认" in text:
        return "待确认"
    if "通过" in text:
        return "通过"
    return ""


def parse_count(section: str, label: str) -> Optional[int]:
    aliases = {
        "红色风险": ("红色风险", "红色预警", "高风险", "高"),
        "黄色预警": ("黄色预警", "黄色风险", "中风险", "中"),
        "蓝色提示": ("蓝色提示", "蓝色风险", "低风险", "低"),
    }.get(label, (label,))
    normalized = re.sub(r"\*\*\s*([^*]+?)\s*\*\*", r"\1", str(section or ""))
    for raw_line in normalized.splitlines():
        line = re.sub(r"^[^A-Za-z0-9\u4e00-\u9fff]+", "", raw_line.strip())
        line = re.sub(r"[\ufe0f]+", "", line)
        for alias in aliases:
            if not line.startswith(alias):
                continue
            rest = line[len(alias):].lstrip()
            if not rest.startswith((":", "：")):
                continue
            match = re.search(r"[:：]\s*(\d+|无)\s*[项条个]?", rest)
            if match:
                value = match.group(1)
                return 0 if value == "无" else int(value)
    return None


def parse_field_line(line: str, label: str) -> Optional[str]:
    normalized = str(line or "").strip()
    normalized = re.sub(r"\*\*\s*([^*]+?)\s*\*\*", r"\1", normalized)
    for colon in ("：", ":"):
        prefix = label + colon
        if normalized.startswith(prefix):
            return normalized[len(prefix):].strip()
    index = normalized.find(label + "：")
    if index >= 0:
        return normalized[index + len(label) + 1:].strip()
    index = normalized.find(label + ":")
    if index >= 0:
        return normalized[index + len(label) + 1:].strip()
    return None


def parse_details(
    section: str,
    parser_diagnostics: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, str]]:
    details: List[Dict[str, str]] = []
    current: Optional[Dict[str, str]] = None
    diagnostics = parser_diagnostics if isinstance(parser_diagnostics, dict) else {}
    dropped_reasons = diagnostics.setdefault("droppedDetailReasons", {})

    def drop_unlabeled_line() -> None:
        dropped_reasons["unlabeledLine"] = to_int(dropped_reasons.get("unlabeledLine")) + 1

    for raw_line in clean_ai_reference_text(section).split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        if is_meta_analysis_line(line):
            continue
        if re.fullmatch(r"```[A-Za-z0-9_-]*|[-*_]{3,}", line):
            continue
        if line in ("无", "无风险", "未发现风险", "暂无审查明细", "无审查明细"):
            continue

        title = parse_field_line(re.sub(r"^\d+[\.、]\s*", "", line), "问题标题")
        if title is not None:
            if current:
                details.append(current)
            current = {
                "issueTitle": title,
                "riskLevel": "",
                "rule": "",
                "location": "",
                "originalSnippet": "",
                "description": "",
                "suggestion": "",
                "handleType": "",
            }
            continue

        if not current:
            drop_unlabeled_line()
            continue

        field_map = [
            ("风险等级", "riskLevel", normalize_risk_level),
            ("对应规则", "rule", str),
            ("问题位置", "location", str),
            ("原文片段", "originalSnippet", str),
            ("问题说明", "description", str),
            ("修改建议", "suggestion", str),
            ("建议处理方式", "handleType", normalize_handle_type),
        ]
        matched = False
        for label, key, normalizer in field_map:
            value = parse_field_line(line, label)
            if value is not None:
                current[key] = normalizer(value).strip()
                matched = True
                break
        if matched:
            continue

        drop_unlabeled_line()

    if current:
        details.append(current)
    return details


def normalize_risk_level(value: Any) -> str:
    text = str(value or "").strip()
    text = re.sub(r"\*\*\s*([^*]+?)\s*\*\*", r"\1", text)
    compact = re.sub(r"[\s\ufe0f：:；;，,。()（）【】\[\]]+", "", text)
    compact_lower = compact.lower()
    if "红色风险" in text:
        return "红色风险"
    if "红色预警" in text:
        return "红色风险"
    if "黄色预警" in text:
        return "黄色预警"
    if "黄色风险" in text:
        return "黄色预警"
    if "蓝色提示" in text:
        return "蓝色提示"
    if "蓝色风险" in text:
        return "蓝色提示"
    if compact_lower in ("red", "redrisk", "high", "highrisk", "critical", "serious"):
        return "红色风险"
    if compact_lower in ("yellow", "yellowrisk", "medium", "mediumrisk", "warning"):
        return "黄色预警"
    if compact_lower in ("blue", "bluerisk", "low", "lowrisk", "info", "tip"):
        return "蓝色提示"
    if compact.startswith("⛔") or compact in ("高", "高风险", "红色", "红"):
        return "红色风险"
    if compact.startswith("⚠") or compact in ("中", "中风险", "中等", "黄色", "黄"):
        return "黄色预警"
    if compact.startswith("ℹ") or compact in ("低", "低风险", "蓝色", "蓝"):
        return "蓝色提示"
    if compact.startswith(("🚨", "❌", "🔴", "🟥")):
        return "红色风险"
    if compact.startswith(("🟡", "🟨")):
        return "黄色预警"
    if compact.startswith(("🔵", "🟦")):
        return "蓝色提示"
    return text


def canonicalRiskLevel(level: Any) -> str:
    text = normalize_risk_level(level)
    if text in CANONICAL_RISK_LEVELS:
        return text
    raw = str(level or "")
    if any(token in raw for token in ("红", "高", "严重", "重大")):
        return "红色风险"
    if any(token in raw for token in ("黄", "中", "预警", "一般")):
        return "黄色预警"
    if any(token in raw for token in ("蓝", "低", "提示", "轻微")):
        return "蓝色提示"
    return text


def risk_level_format_uses_emoji() -> bool:
    style = str(env_value(RISK_LEVEL_FORMAT_ENV, "") or "").strip().lower()
    if style in ("bracket", "fallback", "plain", "noemoji", "no-emoji", "text"):
        return False
    if style in ("emoji", "icon", "icons"):
        return True
    return env_bool(RISK_LEVEL_EMOJI_ENABLED_ENV, True)


def formatRiskLevel(level: Any) -> str:
    canonical = canonicalRiskLevel(level)
    if canonical not in CANONICAL_RISK_LEVELS:
        return str(level or "").strip()
    labels = RISK_LEVEL_EMOJI_LABELS if risk_level_format_uses_emoji() else RISK_LEVEL_BRACKET_LABELS
    return labels[canonical]


def buildRiskStatsText(parsed: Dict[str, Any]) -> str:
    return "\n".join([
        "【风险统计】",
        "{}：{}项".format(formatRiskLevel("red"), int(parsed.get("redCount") or 0)),
        "{}：{}项".format(formatRiskLevel("yellow"), int(parsed.get("yellowCount") or 0)),
        "{}：{}项".format(formatRiskLevel("blue"), int(parsed.get("blueCount") or 0)),
    ])


def ensure_risk_stats_text(parsed: Dict[str, Any]) -> str:
    stats_text = buildRiskStatsText(parsed)
    parsed["riskStatsText"] = stats_text
    return stats_text


def normalize_handle_type(value: Any) -> str:
    text = str(value or "").strip()
    if "修改后再提交" in text:
        return "修改后再提交"
    if "人工确认" in text:
        return "人工确认"
    if "可忽略" in text:
        return "可忽略"
    return text


def validate_details(details: List[Dict[str, str]]) -> bool:
    required = ["issueTitle", "riskLevel", "description"]
    for item in details:
        if any(not item.get(key) for key in required):
            return False
    return True


def normalizeReviewDetails(details: Any) -> List[Dict[str, Any]]:
    normalized: List[Dict[str, Any]] = []
    if not isinstance(details, list):
        return normalized
    for item in details:
        if not isinstance(item, dict):
            continue
        if review_detail_has_business_content(item):
            normalized.append(dict(item))
    return normalized


def normalize_parsed_review_details(parsed: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw_details = parsed.get("details") if isinstance(parsed, dict) else []
    raw_count = len(raw_details) if isinstance(raw_details, list) else 0
    normalized = normalizeReviewDetails(raw_details)
    parsed["details"] = normalized
    if "rawReviewDetailsCount" not in parsed:
        parsed["rawReviewDetailsCount"] = raw_count
    parsed["normalizedReviewDetailsCount"] = len(normalized)
    parsed["aiRiskDetailCount"] = len(normalized)
    parsed["subTableHiddenWhenEmpty"] = len(normalized) <= 0
    ensure_risk_stats_text(parsed)
    return normalized


def review_detail_count_log_detail(parsed: Dict[str, Any], payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    normalize_parsed_review_details(parsed)
    detail = {
        "parseProtocol": str(parsed.get("parseProtocol") or ""),
        "rawReviewDetailsCount": int(parsed.get("rawReviewDetailsCount") or 0),
        "normalizedReviewDetailsCount": int(parsed.get("normalizedReviewDetailsCount") or 0),
        "droppedReviewDetailsCount": int(parsed.get("droppedReviewDetailsCount") or 0),
        "defaultedDetailFieldCount": int(parsed.get("defaultedDetailFieldCount") or 0),
        "droppedDetailReasons": dict(parsed.get("droppedDetailReasons") or {}),
        "modelStatsConflict": bool(parsed.get("modelStatsConflict")),
        "aiRiskDetailCount": int(parsed.get("aiRiskDetailCount") or 0),
        "subTableHiddenWhenEmpty": bool(parsed.get("subTableHiddenWhenEmpty")),
    }
    if isinstance(payload, dict):
        detail["decisionCategoryResult"] = build_decision_category_result_log(payload)
        source_diagnostics = payload.get("_sourceDiagnostics")
        if isinstance(source_diagnostics, dict):
            hard_rule_diagnostics = source_diagnostics.get("hardRules")
            if isinstance(hard_rule_diagnostics, dict):
                detail["hardRules"] = dict(hard_rule_diagnostics)
            rule_catalog_diagnostics = source_diagnostics.get("ruleCatalog")
            if isinstance(rule_catalog_diagnostics, dict):
                detail["ruleCatalog"] = dict(rule_catalog_diagnostics)
    return detail


def build_decision_category_result_log(payload: Dict[str, Any]) -> Dict[str, Any]:
    result = current_decision_item_result(payload)
    if not result:
        return {
            "enabled": env_bool(DECISION_ITEM_AI_ENABLED_ENV, True),
            "callSuccess": False,
            "parseSuccess": False,
            "primaryCategory": "",
            "categoryNames": [],
            "decisionLevel": "",
            "financeLabelAllowed": None,
            "manualReviewRequired": False,
            "manualReviewReason": "",
            "warnings": [],
        }
    return {
        "enabled": bool(result.get("enabled")),
        "callSuccess": bool(result.get("callSuccess") or result.get("success")),
        "parseSuccess": bool(result.get("parseSuccess") or result.get("success")),
        "primaryCategory": str(result.get("primaryCategory") or result.get("primaryItem") or ""),
        "categoryNames": decision_item_values(result),
        "decisionLevel": decision_level_value(result),
        "financeLabelAllowed": result.get("financeLabelAllowed"),
        "manualReviewRequired": bool(result.get("manualReviewRequired") or result.get("needManualConfirm")),
        "manualReviewReason": normalize_decision_text(result.get("manualReviewReason")),
        "warnings": list(result.get("warnings") or [])[:10],
    }


def review_detail_has_business_content(row: Any, fields: Optional[Dict[str, str]] = None) -> bool:
    for value in review_detail_business_values(row, fields):
        if review_detail_value_has_content(value):
            return True
    return False


def review_detail_business_values(row: Any, fields: Optional[Dict[str, str]] = None) -> List[Any]:
    values: List[Any] = []
    keys = review_detail_business_keys(fields)
    if isinstance(row, list):
        for control in row:
            if not isinstance(control, dict):
                continue
            field_id = str(control.get("fieldId") or control.get("key") or "")
            if field_id not in keys:
                continue
            if "fieldData" in control:
                values.append(control.get("fieldData"))
            elif "value" in control:
                values.append(control.get("value"))
        return values
    if not isinstance(row, dict):
        return values
    for key in keys:
        if key in row:
            values.append(row.get(key))
    for container_key in ("formData", "data", "values"):
        nested = row.get(container_key)
        if isinstance(nested, dict):
            for key in keys:
                if key in nested:
                    values.append(nested.get(key))
    return values


def review_detail_business_keys(fields: Optional[Dict[str, str]] = None) -> set:
    keys = set(DETAIL_BUSINESS_KEYS)
    if isinstance(fields, dict):
        for logical_key in DETAIL_BUSINESS_FIELD_KEYS:
            field_id = str(fields.get(logical_key) or "").strip()
            if field_id:
                keys.add(field_id)
    return keys


def review_detail_value_has_content(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (int, float)):
        return True
    if isinstance(value, list):
        return any(review_detail_value_has_content(item) for item in value)
    if isinstance(value, dict):
        text = simple_text_value(value)
        if text:
            return True
        return any(review_detail_value_has_content(item) for item in value.values())
    return bool(value)


def normalize_detail_defaults(details: List[Dict[str, str]]) -> List[Dict[str, str]]:
    normalized: List[Dict[str, str]] = []
    for item in details:
        detail = {
            str(key): clean_ai_reference_text(value)
            for key, value in dict(item or {}).items()
        }
        for key in ("originalSnippet", "description", "suggestion"):
            detail[key] = clean_detail_output_text(detail.get(key))
        description = str(detail.get("description") or "").strip()
        issue_title = str(detail.get("issueTitle") or "").strip()

        if not issue_title:
            issue_title = first_non_empty_line(description) or "未命名问题"
        if not description:
            description = issue_title if issue_title != "未命名问题" else "AI返回明细字段不完整，请人工复核"

        detail["issueTitle"] = issue_title
        detail["riskLevel"] = normalize_detail_risk_level(detail.get("riskLevel"))
        detail["rule"] = normalize_detail_rule(detail.get("rule")) or "AI未返回对应规则"
        detail["location"] = str(detail.get("location") or "正文").strip()
        detail["originalSnippet"] = str(detail.get("originalSnippet") or "").strip()
        detail["description"] = description
        detail["suggestion"] = str(detail.get("suggestion") or "请人工复核并完善").strip()
        detail["handleType"] = normalize_handle_type(
            detail.get("handleType") or default_handle_type_for_risk(detail["riskLevel"])
        )
        normalized.append(detail)
    return normalized


def default_handle_type_for_risk(risk_level: Any) -> str:
    canonical = canonicalRiskLevel(risk_level)
    if canonical == "红色风险":
        return "修改后再提交"
    if canonical == "黄色预警":
        return "人工确认"
    return "可忽略"


def normalize_detail_rule(value: Any) -> str:
    """Keep the rule field to its identifier and name, never model commentary."""
    text = clean_ai_reference_text(value)
    if not text:
        return ""
    text = re.sub(r"\s*\n\s*", " ", text).strip()
    reasoning_start = re.search(
        r"\s*(?:[（(]\s*)?(?:注(?:释)?|说明|分析|判断|推断|修正|更正|复核|补充说明)\s*[：:].*$"
        r"|\s*[（(]\s*根据(?:规则速览|参考资料|系统指令|知识库).*$",
        text,
        flags=re.IGNORECASE,
    )
    if reasoning_start:
        text = text[:reasoning_start.start()].rstrip(" \t（(")
    return text.strip()


def normalize_detail_risk_level(value: Any) -> str:
    canonical = canonicalRiskLevel(value)
    return canonical if canonical in CANONICAL_RISK_LEVELS else "蓝色提示"


def count_risks(details: List[Dict[str, str]]) -> Dict[str, int]:
    counts = {"red": 0, "yellow": 0, "blue": 0}
    for item in details:
        level = canonicalRiskLevel(item.get("riskLevel"))
        if level == "红色风险":
            counts["red"] += 1
        elif level == "黄色预警":
            counts["yellow"] += 1
        elif level == "蓝色提示":
            counts["blue"] += 1
    return counts


def adjust_conclusion(conclusion: str, counts: Dict[str, int]) -> str:
    return derive_review_conclusion(counts)


def sanitize_details(details: List[Dict[str, str]]) -> List[Dict[str, str]]:
    safe: List[Dict[str, str]] = []
    for item in details:
        safe.append({
            "issueTitle": clean_ai_reference_text(item.get("issueTitle", "")),
            "riskLevel": clean_ai_reference_text(item.get("riskLevel", "")),
            "rule": clean_ai_reference_text(item.get("rule", "")),
            "location": clean_ai_reference_text(item.get("location", "")),
            # 原文片段用于复核时定位问题所在的具体文字；仅清除模型返回的引用元数据。
            "originalSnippet": clean_detail_output_text(item.get("originalSnippet", "")),
            "description": clean_detail_output_text(item.get("description", "")),
            "suggestion": clean_detail_output_text(item.get("suggestion", "")),
            "handleType": clean_ai_reference_text(item.get("handleType", "")),
        })
    return safe


def enter_request_once(request_id: str) -> bool:
    if not request_id:
        return True
    if request_id in IN_FLIGHT_REQUEST_IDS:
        return False
    IN_FLIGHT_REQUEST_IDS.add(request_id)
    return True


def leave_request_once(request_id: str) -> None:
    if request_id:
        IN_FLIGHT_REQUEST_IDS.discard(request_id)


def prepare_trial_review_receipt(
    payload: Dict[str, Any],
    review_count: int,
    now_ms: Optional[int] = None,
) -> Dict[str, Any]:
    request_id = str(payload.get("requestId") or "").strip()
    now_value = current_time_ms() if now_ms is None else int(now_ms)
    existing = find_existing_trial_review_record(payload)
    if not existing:
        parsed = {
            "reviewConclusion": "",
            "documentSummary": "",
            "riskSummary": "",
            "redCount": 0,
            "yellowCount": 0,
            "blueCount": 0,
            "details": [],
        }
        record_id = create_review_record(payload, parsed, now_value, "审查中", review_count)
        payload["_trialReviewRecordId"] = record_id
        return {
            "startReview": True,
            "recordId": record_id,
            "created": True,
        }

    record_id = extract_record_id(existing)
    form_data = extract_source_form_data(existing) or {}
    fields = REVIEW_RECORD_FIELDS
    status = simple_text_value(form_data.get(fields["reviewStatus"]))
    payload["_trialReviewRecordId"] = record_id

    if status in ("审查完成", "审查失败"):
        return {
            "startReview": False,
            "recordId": record_id,
            "response": build_trial_result_from_record(existing, request_id),
        }

    lease_time = review_record_timestamp_ms(existing, form_data)
    lease_fresh = status == "审查中" and lease_time > 0 and now_value - lease_time < TRIAL_REVIEW_LEASE_MS
    if lease_fresh:
        response = build_accepted_result(
            request_id,
            "Trial review is already processing; duplicate request skipped",
            record_id,
        )
        response["idempotent"] = True
        return {
            "startReview": False,
            "recordId": record_id,
            "response": response,
        }

    processing_data = {
        fields["reviewStatus"]: "审查中",
        fields["reviewConclusion"]: "",
        fields["riskSummary"]: "",
        fields["redCount"]: 0,
        fields["yellowCount"]: 0,
        fields["blueCount"]: 0,
        fields["reviewTime"]: now_value,
        fields["reviewCount"]: review_count,
        fields["detailTable"]: [],
    }
    update_trial_review_record(payload, record_id, processing_data)
    payload["_trialLeaseResumed"] = True
    return {
        "startReview": True,
        "recordId": record_id,
        "resumed": True,
    }


def find_existing_trial_review_record(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not env_bool("YIDA_IDEMPOTENCY_QUERY_ENABLED", True):
        return None
    request_id = str(payload.get("requestId") or "").strip()
    if not request_id:
        return None

    query_payload = dict(review_record_write_payload(payload))
    query_payload["sourceFormUuid"] = REVIEW_RECORD_FORM_UUID
    query_payload["formUuid"] = REVIEW_RECORD_FORM_UUID
    app_type, user_id, system_token, access_token = dingtalk_yida_write_openapi_context(query_payload)
    query_payload["userId"] = user_id
    fields = REVIEW_RECORD_FIELDS
    conditions = [{
        "key": fields["sourceInstanceId"],
        "value": request_id,
        "type": "TEXT",
        "operator": "eq",
        "componentName": "TextField",
    }]

    id_data = fetch_dingtalk_yida_form_instance_ids_by_search(
        query_payload,
        app_type,
        user_id,
        system_token,
        access_token,
        json.dumps(conditions, ensure_ascii=False),
        "queryTrialReviewRecordIds",
    )
    form_instance_ids = extract_form_instance_ids_from_response(id_data)[:10]
    if not form_instance_ids:
        return None

    data = fetch_dingtalk_yida_form_instances_by_ids(
        query_payload,
        REVIEW_RECORD_FORM_UUID,
        form_instance_ids,
        app_type,
        user_id,
        system_token,
        access_token,
        "queryTrialReviewRecords",
    )
    matches: List[Dict[str, Any]] = []
    for raw_row in normalize_rows(data):
        if not isinstance(raw_row, dict):
            continue
        row = dict(raw_row)
        form_data = parse_instance_value(row.get("instanceValue"))
        if not form_data:
            form_data = extract_source_form_data(row) or {}
        form_instance_id = first_non_empty([
            row.get("formInstId"),
            row.get("formInstanceId"),
            row.get("instanceId"),
        ])
        if form_instance_id:
            row["formInstId"] = form_instance_id
            row["formInstanceId"] = form_instance_id
        if form_data:
            row["formData"] = form_data
        form_data = extract_source_form_data(row) or {}
        row_request_id = simple_text_value(form_data.get(fields["sourceInstanceId"]))
        if row_request_id == request_id:
            matches.append(row)
    if not matches:
        return None
    matches.sort(
        key=lambda item: review_record_timestamp_ms(item, extract_source_form_data(item) or {}),
        reverse=True,
    )
    return matches[0]


def review_record_timestamp_ms(record: Dict[str, Any], form_data: Dict[str, Any]) -> int:
    fields = REVIEW_RECORD_FIELDS
    candidates = [
        form_data.get(fields["reviewTime"]),
        record.get("modifiedTime"),
        record.get("updateTime"),
        record.get("gmtModified"),
        record.get("createTime"),
    ]
    for value in candidates:
        timestamp = parse_timestamp_ms(value)
        if timestamp:
            return timestamp
    return 0


def parse_timestamp_ms(value: Any) -> int:
    if value is None or value == "":
        return 0
    if isinstance(value, (int, float)):
        numeric = int(value)
        return numeric * 1000 if 0 < numeric < 100000000000 else numeric
    text = simple_text_value(value).strip()
    if not text:
        return 0
    if re.fullmatch(r"\d+", text):
        return parse_timestamp_ms(int(text))
    try:
        normalized = text.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return int(parsed.timestamp() * 1000)
    except (TypeError, ValueError):
        return 0


def build_trial_result_from_record(record: Dict[str, Any], request_id: str) -> Dict[str, Any]:
    fields = REVIEW_RECORD_FIELDS
    form_data = extract_source_form_data(record) or {}
    status_text = simple_text_value(form_data.get(fields["reviewStatus"]))
    success = status_text == "审查完成"
    details = review_record_details_from_form_data(form_data)
    parsed = {
        "reviewConclusion": simple_text_value(form_data.get(fields["reviewConclusion"])),
        "documentSummary": simple_text_value(form_data.get(fields["summary"])),
        "riskSummary": simple_text_value(form_data.get(fields["riskSummary"])),
        "redCount": to_int(form_data.get(fields["redCount"])),
        "yellowCount": to_int(form_data.get(fields["yellowCount"])),
        "blueCount": to_int(form_data.get(fields["blueCount"])),
        "details": details,
    }
    conclusion = parsed["reviewConclusion"] or "待确认"
    result = build_result(
        success,
        "completed" if success else "failed",
        extract_record_id(record),
        parsed,
        decide_route(parsed["redCount"], conclusion),
        "" if success else parsed["riskSummary"],
    )
    result["requestId"] = request_id
    result["backgroundMode"] = False
    result["idempotent"] = True
    result["decisionItems"] = form_data.get(fields["decisionItems"]) or []
    result["decisionLevel"] = simple_text_value(form_data.get(fields["decisionLevel"]))
    result["decisionConfidence"] = simple_text_value(form_data.get(fields["decisionConfidence"]))
    result["decisionBasis"] = simple_text_value(form_data.get(fields["decisionBasis"]))
    result["decisionNeedManual"] = simple_text_value(form_data.get(fields["decisionNeedManual"]))
    result["decisionSummary"] = simple_text_value(form_data.get(fields["decisionSummary"]))
    return result


def review_record_details_from_form_data(form_data: Dict[str, Any]) -> List[Dict[str, str]]:
    fields = REVIEW_RECORD_FIELDS
    raw_rows = form_data.get(fields["detailTable"])
    if not isinstance(raw_rows, list):
        return []
    details: List[Dict[str, str]] = []
    for row in raw_rows:
        if not isinstance(row, dict):
            continue
        details.append({
            "issueTitle": simple_text_value(row.get(fields["detailIssueTitle"])),
            "riskLevel": simple_text_value(row.get(fields["detailRiskLevel"])),
            "rule": simple_text_value(row.get(fields["detailRule"])),
            "location": simple_text_value(row.get(fields["detailLocation"])),
            "description": simple_text_value(row.get(fields["detailDescription"])),
            "suggestion": simple_text_value(row.get(fields["detailSuggestion"])),
            "handleType": simple_text_value(row.get(fields["detailHandleType"])),
        })
    return details


def build_idempotent_result_if_done(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if payload.get("mode") != "formal":
        return None
    if formal_force_review_reason(payload):
        return None
    record = find_existing_formal_review_record(payload)
    if not record:
        return None
    form_data = extract_source_form_data(record) or {}
    fields = REVIEW_RECORD_FIELDS
    review_status = simple_text_value(form_data.get(fields["reviewStatus"]))
    success = review_status == "审查完成"
    conclusion = simple_text_value(form_data.get(fields["reviewConclusion"])) or "待确认"
    parsed = {
        "reviewConclusion": conclusion,
        "riskSummary": simple_text_value(form_data.get(fields["riskSummary"])),
        "redCount": to_int(form_data.get(fields["redCount"])),
        "yellowCount": to_int(form_data.get(fields["yellowCount"])),
        "blueCount": to_int(form_data.get(fields["blueCount"])),
        "details": [],
    }
    route_decision = (
        decide_route(parsed.get("redCount"), conclusion)
        if success
        else "manual_review"
    )
    result = build_result(
        success,
        "completed" if success else "failed",
        extract_record_id(record),
        parsed,
        route_decision,
        "" if success else parsed["riskSummary"],
    )
    result["requestId"] = payload.get("requestId")
    result["idempotent"] = True
    result["flowActionStatus"] = "not_attempted"
    result["warnings"] = [
        "formal review terminal state already exists; duplicate request skipped"
    ]
    return result


def should_force_formal_submit_review(payload: Dict[str, Any]) -> bool:
    return bool(formal_force_review_reason(payload))


def formal_force_review_reason(payload: Dict[str, Any]) -> str:
    if payload.get("mode") != "formal":
        return ""
    trigger_reason = formal_submit_trigger_reason(payload)
    if trigger_reason:
        return trigger_reason
    max_count = formal_submit_review_always_trigger_max_count()
    if current_formal_review_count(payload) > max_count:
        return ""
    if is_formal_submit_request_id(payload):
        return "timestamp_request_id"
    return ""


def idempotency_log_detail(payload: Dict[str, Any]) -> Dict[str, Any]:
    reason = formal_force_review_reason(payload)
    return {
        "forceReview": bool(reason),
        "forceReviewReason": reason,
        "currentReviewCount": current_formal_review_count(payload),
        "requestId": str(payload.get("requestId") or ""),
    }


def current_formal_review_count(payload: Dict[str, Any]) -> int:
    return to_int(payload.get("aiReviewCount") or payload.get("reviewCount"))


def formal_submit_review_always_trigger_max_count() -> int:
    configured = to_int(env_value("YIDA_FORMAL_SUBMIT_REVIEW_ALWAYS_TRIGGER_MAX_COUNT", "2"))
    return configured if configured >= 0 else 2


def is_formal_submit_request_id(payload: Dict[str, Any]) -> bool:
    request_id = str(payload.get("requestId") or "").strip()
    if not request_id.lower().startswith("formal-"):
        return False
    return bool(re.search(r"-\d{10,}$", request_id))


def find_existing_formal_review_record(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not env_bool("YIDA_IDEMPOTENCY_QUERY_ENABLED", True):
        return None
    app_type = str(payload.get("appType") or APP_TYPE_DEFAULT)
    form_uuid = str(payload.get("sourceFormUuid") or "").strip()
    source_inst_id = str(payload.get("sourceFormInstId") or payload.get("formInstId") or "").strip()
    request_id = str(payload.get("requestId") or "").strip()
    if not form_uuid and not source_inst_id and not request_id:
        return None

    fields = REVIEW_RECORD_FIELDS
    conditions = []
    if source_inst_id:
        conditions.append({
            "key": fields["sourceInstanceId"],
            "value": source_inst_id,
            "type": "TEXT",
            "operator": "eq",
            "componentName": "TextField",
        })
    elif request_id:
        conditions.append({
            "key": fields["sourceInstanceId"],
            "value": request_id,
            "type": "TEXT",
            "operator": "eq",
            "componentName": "TextField",
        })

    try:
        current_review_count = current_formal_review_count(payload)
        params: Dict[str, Any] = {
            "appType": app_type,
            "formUuid": REVIEW_RECORD_FORM_UUID,
            "currentPage": 1,
            "pageSize": 10,
        }
        if conditions:
            params["searchFieldJson"] = json.dumps(conditions, ensure_ascii=False)
        data = yida_get(app_type, "/dingtalk/web/{}/v1/form/searchFormDatas.json".format(app_type), params)
        ensure_yida_success(data, "query review record")
        rows = normalize_rows(data)
        for row in rows:
            form_data = extract_source_form_data(row) or {}
            row_source_uuid = simple_text_value(form_data.get(fields["sourceFormUuid"]))
            row_source_inst_id = simple_text_value(form_data.get(fields["sourceInstanceId"]))
            row_status = simple_text_value(form_data.get(fields["reviewStatus"]))
            if form_uuid and row_source_uuid and row_source_uuid != form_uuid:
                continue
            if source_inst_id and row_source_inst_id != source_inst_id:
                continue
            if row_status in ("审查完成", "审查失败"):
                row_review_count = to_int(form_data.get(fields["reviewCount"]))
                if row_review_count > current_review_count:
                    return row if isinstance(row, dict) else None
    except Exception:
        return None
    return None


def normalize_rows(data: Any) -> List[Any]:
    if isinstance(data, list):
        return data
    if not isinstance(data, dict):
        return []
    for key in ("data", "result", "content", "values"):
        value = data.get(key)
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            rows = normalize_rows(value)
            if rows:
                return rows
    return []


def is_submit_success_trigger(payload: Dict[str, Any]) -> bool:
    return bool(formal_submit_trigger_reason(payload))


def is_formal_process_connector_trigger(payload: Dict[str, Any]) -> bool:
    if not isinstance(payload, dict) or payload.get("mode") != "formal":
        return False
    return formal_submit_trigger_reason(payload) in ("yida_process_connector", "process_connector")


def requires_formal_reset_before_background(payload: Dict[str, Any]) -> bool:
    return is_formal_process_connector_trigger(payload)


def formal_submit_trigger_reason(payload: Dict[str, Any]) -> str:
    if not isinstance(payload, dict):
        return ""
    values = [
        payload.get("reviewTrigger"),
        payload.get("triggerSource"),
        payload.get("triggerType"),
        payload.get("eventType"),
        payload.get("eventName"),
        payload.get("source"),
    ]
    text = " ".join(str(value or "") for value in values).strip().lower()
    compact = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", text)
    trigger_tokens = (
        ("yidaprocessconnector", "yida_process_connector"),
        ("processconnector", "process_connector"),
        ("submitsuccess", "submit_success"),
        ("aftersubmit", "afterSubmit"),
        ("formsubmit", "form_submit"),
        ("resubmit", "resubmit"),
        ("提交成功", "提交成功"),
        ("提交后", "提交后"),
        ("重新提交", "重新提交"),
        ("再次提交", "再次提交"),
    )
    for token, reason in trigger_tokens:
        if token in compact:
            return reason
    return ""


def persist_success(
    payload: Dict[str, Any],
    parsed: Dict[str, Any],
    review_count: int,
    return_modify_count: int,
    decision_item_result: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    mode = payload["mode"]
    if isinstance(decision_item_result, dict):
        payload["_decisionItemResult"] = decision_item_result
    apply_deterministic_reviews(payload, parsed)
    normalize_parsed_review_details(parsed)
    apply_generated_document_summary(payload, parsed)
    now_ms = current_time_ms()
    record_id = str(payload.get("_trialReviewRecordId") or "")
    if mode == "trial" and record_id:
        update_trial_review_record(
            payload,
            record_id,
            build_trial_review_result_update_data(
                payload,
                parsed,
                now_ms,
                "审查完成",
                review_count,
            ),
        )
    else:
        record_id = create_review_record(payload, parsed, now_ms, "审查完成", review_count)

    route_decision = decide_route(parsed.get("redCount"), parsed.get("reviewConclusion"))
    new_return_count = return_modify_count
    if mode == "formal" and route_decision == "return_to_drafter":
        new_return_count = return_modify_count + 1

    warnings: List[str] = list(payload.get("_warnings") or [])
    task_warning = ""
    flow_action_attempted = False
    if mode == "formal":
        detail_warning = update_formal_success(payload, parsed, record_id, now_ms, review_count, new_return_count)
        if detail_warning:
            warnings.append(detail_warning)
        flow_action_attempted = env_bool("YIDA_WRITE_ENABLED", True)
        task_warning = safe_complete_flow_task(payload, route_decision, "AI自动审查完成")
        if task_warning:
            warnings.append(task_warning)
        notify_warning = notify_formal_review_result(payload, parsed, route_decision, False)
        if notify_warning:
            warnings.append(notify_warning)

    result_status = "completed"
    if mode == "formal" and task_warning:
        result_status = "flow_pending"
    result = build_result(True, result_status, record_id, parsed, route_decision, "")
    result["requestId"] = payload.get("requestId")
    result["reviewTime"] = now_ms
    result["warnings"] = warnings
    result["decisionCategoryResult"] = build_decision_category_result_log(payload)
    result["flowActionStatus"] = (
        ("pending" if task_warning else "completed")
        if mode == "formal" and flow_action_attempted
        else "not_attempted"
    )
    if result_status == "flow_pending":
        result["flowActionWarning"] = task_warning
    attempts = list(payload.get("_restartAttempts") or [])
    if attempts:
        result["restartAttempts"] = attempts[-10:]
    if mode == "formal":
        diagnostics_warning = safe_write_flow_diagnostics(payload, result)
        if diagnostics_warning:
            warnings.append(diagnostics_warning)
            result["warnings"] = warnings
        attempts = list(payload.get("_restartAttempts") or [])
        if attempts:
            result["restartAttempts"] = attempts[-10:]
    return result


def apply_generated_document_summary(payload: Dict[str, Any], parsed: Dict[str, Any]) -> None:
    generated = normalize_document_summary(parsed.get("documentSummary"))
    parsed["documentSummary"] = generated
    if not generated:
        return
    if str(payload.get("summary") or "").strip():
        return
    payload["summary"] = generated
    payload["_summaryGeneratedByAi"] = True


def review_result_log_status_and_code(result: Dict[str, Any], payload: Dict[str, Any]) -> Tuple[str, str]:
    if result.get("status") == "flow_pending":
        return "warning", "{}_pending".format(
            str(result.get("routeDecision") or "flow_action")
        )
    return "completed", str(result.get("routeDecision") or payload.get("mode") or "trial")


def log_success_diagnostics(context, request_id: str, result: Dict[str, Any], payload: Dict[str, Any]) -> None:
    warnings = list(result.get("warnings") or [])
    attempts = list(result.get("restartAttempts") or payload.get("_restartAttempts") or [])
    if not warnings and not attempts:
        return
    diagnostics = {
        "requestId": request_id or "unknown",
        "status": result.get("status") or "completed",
        "code": review_result_log_status_and_code(result, payload)[1],
        "flowAction": {
            "processInstanceId": mask_identifier(str(payload.get("processInstanceId") or payload.get("procInstId") or "")),
            "taskId": mask_identifier(str(payload.get("taskId") or "")),
            "currentActivityId": str(payload.get("currentActivityId") or payload.get("activityId") or payload.get("currentNodeId") or ""),
            "targetActivityId": str(payload.get("targetActivityId") or ""),
            "flowTaskUserId": mask_identifier(str(resolve_flow_action_user_id(payload) or "")),
            "status": result.get("flowActionStatus") or ("pending" if result.get("status") == "flow_pending" else ""),
        },
        "warnings": warnings[-5:],
    }
    if attempts:
        diagnostics["restartAttempts"] = attempts[-10:]
    text = json.dumps(diagnostics, ensure_ascii=False)
    try:
        if context is not None and hasattr(context, "log"):
            context.log(text)
            return
    except Exception:
        pass
    try:
        print(text)
    except Exception:
        pass


def safe_write_flow_diagnostics(payload: Dict[str, Any], result: Dict[str, Any]) -> str:
    if payload.get("mode") != "formal":
        return ""
    try:
        field_id = resolve_flow_diagnostics_field_id(payload)
        if not field_id:
            return "{} is not configured; flow diagnostics writeback skipped".format(FLOW_DIAGNOSTICS_FIELD_ENV)
        update_source_record(payload, {
            field_id: build_flow_diagnostics_text(payload, result),
        })
        return ""
    except Exception as err:
        return "flow diagnostics writeback failed: " + safe_error(err, 500)


def resolve_flow_diagnostics_field_id(payload: Dict[str, Any]) -> str:
    fields = get_form_config(payload)
    return first_non_empty([
        fields.get("flowDiagnostics"),
        env_value(FLOW_DIAGNOSTICS_FIELD_ENV, ""),
    ])


def build_flow_diagnostics_text(payload: Dict[str, Any], result: Dict[str, Any]) -> str:
    diagnostics = build_flow_writeback_diagnostics(payload, result)
    text = json.dumps(diagnostics, ensure_ascii=False, indent=2)
    max_chars = max(500, to_int(env_value("YIDA_FLOW_DIAGNOSTICS_MAX_CHARS", str(FLOW_DIAGNOSTICS_MAX_CHARS))))
    if len(text) > max_chars:
        footer = "\n...[truncated]"
        text = text[:max_chars - len(footer)] + footer
    return text


def build_flow_writeback_diagnostics(payload: Dict[str, Any], result: Dict[str, Any]) -> Dict[str, Any]:
    attempts = list(result.get("restartAttempts") or payload.get("_restartAttempts") or [])
    operation_attempts = [item for item in attempts if isinstance(item, dict) and item.get("stage") == "operationRecords"]
    restart_attempts = [item for item in attempts if isinstance(item, dict) and item.get("stage") == "restartInstance"]
    selected_context = latest_attempt_by_stage(attempts, "restartContextSelected")
    diagnostics = {
        "requestId": str(result.get("requestId") or payload.get("requestId") or ""),
        "codeVersion": CODE_VERSION,
        "generatedAt": current_time_ms(),
        "routeDecision": str(result.get("routeDecision") or ""),
        "finalStatus": str(result.get("status") or ""),
        "flowActionWarning": str(result.get("flowActionWarning") or ""),
        "flowAction": {
            "processInstanceId": mask_identifier(str(payload.get("processInstanceId") or payload.get("procInstId") or "")),
            "taskId": mask_identifier(str(payload.get("taskId") or "")),
            "currentActivityId": str(payload.get("currentActivityId") or payload.get("activityId") or payload.get("currentNodeId") or ""),
            "targetActivityId": str(payload.get("targetActivityId") or ""),
            "userId": mask_identifier(str(resolve_flow_action_user_id(payload) or "")),
        },
        "operationRecords": {
            "calls": operation_attempts[-6:],
            "latest": operation_attempts[-1] if operation_attempts else {},
        },
        "restartContextSelected": selected_context,
        "restartInstance": {
            "calls": restart_attempts[-4:],
            "latest": restart_attempts[-1] if restart_attempts else {},
        },
        "decisionCategoryResult": build_decision_category_result_log(payload),
        "reviewDiagnostics": dict(payload.get("_sourceDiagnostics") or {}),
        "warnings": list(result.get("warnings") or [])[-10:],
        "restartAttempts": attempts[-20:],
    }
    return safe_flow_diagnostics_value(diagnostics)


def latest_attempt_by_stage(attempts: List[Any], stage: str) -> Dict[str, Any]:
    for item in reversed(attempts):
        if isinstance(item, dict) and item.get("stage") == stage:
            return item
    return {}


def safe_flow_diagnostics_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return redact_sensitive_text(value)[:1000]
    if isinstance(value, dict):
        return {str(key): safe_flow_diagnostics_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [safe_flow_diagnostics_value(item) for item in value[:50]]
    return redact_sensitive_text(str(value))[:1000]


def handle_failure(context, payload: Dict[str, Any], request_id: str, err: Exception) -> Dict[str, Any]:
    code = getattr(err, "code", "UNEXPECTED_ERROR")
    message = getattr(err, "message", None) or "AI审查失败，请人工审核"
    record_source_diagnostics_failure(payload, err)
    log_status(context, request_id, "failed", code)

    parsed = {
        "reviewConclusion": "待确认",
        "riskSummary": "AI审查失败，请人工审核",
        "redCount": 0,
        "yellowCount": 0,
        "blueCount": 0,
        "details": [],
    }

    parsed["riskSummary"] = build_failure_summary(
        message,
        request_id,
        payload.get("_sourceDiagnostics") or {},
    )
    normalize_parsed_review_details(parsed)
    log_status(context, request_id, "failed", "review_detail_counts", review_detail_count_log_detail(parsed, payload))

    record_id = ""
    warnings: List[str] = list(payload.get("_warnings") or [])
    flow_action_warning = ""
    flow_action_attempted = False
    if payload.get("mode") == "formal":
        try:
            review_count, return_modify_count = get_review_counters(payload)
        except Exception as counter_error:
            review_count = to_int(payload.get("aiReviewCount") or payload.get("reviewCount"))
            return_modify_count = to_int(
                payload.get("aiReturnModifyCount") or payload.get("returnModifyCount")
            )
            warnings.append("failure counters unavailable: " + safe_error(counter_error))
        try:
            record_id = create_review_record(payload, parsed, current_time_ms(), "审查失败", review_count)
        except Exception as record_error:
            warnings.append("failure record writeback failed: " + safe_error(record_error))
        try:
            detail_warning = update_formal_failure(payload, parsed, review_count, return_modify_count)
            if detail_warning:
                warnings.append(detail_warning)
        except Exception as source_error:
            warnings.append("failure source writeback failed: " + safe_error(source_error))
        flow_action_attempted = env_bool("YIDA_WRITE_ENABLED", True)
        flow_action_warning = safe_complete_flow_task(
            payload,
            "manual_review",
            "AI技术异常，转下一人工审核节点处理",
        )
        if flow_action_warning:
            warnings.append(flow_action_warning)
        try:
            notify_warning = notify_formal_review_result(payload, parsed, "manual_review", True)
            if notify_warning:
                warnings.append(notify_warning)
        except Exception as notify_error:
            warnings.append("failure notification failed: " + safe_error(notify_error))
    elif payload.get("mode") == "trial":
        try:
            review_count, _ = get_review_counters(payload)
            record_id = str(payload.get("_trialReviewRecordId") or "")
            if record_id:
                update_trial_review_record(
                    payload,
                    record_id,
                    build_trial_review_result_update_data(
                        payload,
                        parsed,
                        current_time_ms(),
                        "审查失败",
                        review_count,
                    ),
                )
            else:
                record_id = create_review_record(payload, parsed, current_time_ms(), "审查失败", review_count)
        except Exception as side_effect_error:
            warnings.append("failure writeback failed: " + safe_error(side_effect_error))

    result_status = "failed" if not flow_action_warning else "flow_pending"
    result = build_result(False, result_status, record_id, parsed, "manual_review", message)
    result["requestId"] = payload.get("requestId") or request_id
    result["warnings"] = warnings
    result["flowActionStatus"] = (
        ("completed" if not flow_action_warning else "pending")
        if payload.get("mode") == "formal" and flow_action_attempted
        else "not_attempted"
    )
    if flow_action_warning:
        result["flowActionWarning"] = flow_action_warning
    result["decisionCategoryResult"] = build_decision_category_result_log(payload)
    result["payloadDiagnostics"] = build_payload_diagnostics(payload)
    attempts = list(payload.get("_restartAttempts") or [])
    if attempts:
        result["restartAttempts"] = attempts[-10:]
    if payload.get("mode") == "formal":
        diagnostics_warning = safe_write_flow_diagnostics(payload, result)
        if diagnostics_warning:
            warnings.append(diagnostics_warning)
            result["warnings"] = warnings
    log_failure_diagnostics(context, request_id, code, message, warnings, result)
    return result


def log_failure_diagnostics(
    context,
    request_id: str,
    code: str,
    message: str,
    warnings: List[str],
    result: Dict[str, Any],
) -> None:
    diagnostics = {
        "requestId": request_id or "unknown",
        "status": "failed",
        "code": code,
        "errorMessage": str(message or "")[:800],
        "warnings": list(warnings or [])[-5:],
        "decisionCategoryResult": result.get("decisionCategoryResult") or {},
        "payloadDiagnostics": result.get("payloadDiagnostics") or {},
    }
    if result.get("restartAttempts"):
        diagnostics["restartAttempts"] = result.get("restartAttempts")
    text = json.dumps(diagnostics, ensure_ascii=False)
    try:
        if hasattr(context, "error"):
            context.error(text)
            return
    except Exception:
        pass
    try:
        if hasattr(context, "log"):
            context.log(text)
    except Exception:
        pass


def build_result(success: bool, status: str, record_id: str, parsed: Dict[str, Any], route_decision: str, error_message: str) -> Dict[str, Any]:
    normalize_parsed_review_details(parsed)
    return {
        "success": success,
        "status": status,
        "recordId": record_id or "",
        "reviewConclusion": parsed.get("reviewConclusion", ""),
        "documentSummary": parsed.get("documentSummary", ""),
        "riskSummary": parsed.get("riskSummary", ""),
        "redCount": int(parsed.get("redCount") or 0),
        "yellowCount": int(parsed.get("yellowCount") or 0),
        "blueCount": int(parsed.get("blueCount") or 0),
        "riskStatsText": parsed.get("riskStatsText") or buildRiskStatsText(parsed),
        "details": parsed.get("details") or [],
        "rawReviewDetailsCount": int(parsed.get("rawReviewDetailsCount") or 0),
        "normalizedReviewDetailsCount": int(parsed.get("normalizedReviewDetailsCount") or 0),
        "aiRiskDetailCount": int(parsed.get("aiRiskDetailCount") or 0),
        "subTableHiddenWhenEmpty": bool(parsed.get("subTableHiddenWhenEmpty")),
        "routeDecision": route_decision,
        "errorMessage": error_message or "",
    }


def build_failure_summary(
    message: str,
    request_id: str,
    diagnostics: Optional[Dict[str, Any]] = None,
) -> str:
    text = str(message or "AI review failed; manual review required").strip()
    if len(text) > 500:
        text = text[:500] + "...[truncated]"
    if request_id:
        text += "\nrequestId=" + str(request_id)
    json_error = dict((diagnostics or {}).get("jsonError") or {})
    error_message = safe_error(json_error.get("message") or "", 200)
    if error_message:
        text += (
            "\njsonError={}; line={}; column={}; position={}; responseChars={}; likelyTruncated={}"
        ).format(
            error_message,
            max(0, to_int(json_error.get("line"))),
            max(0, to_int(json_error.get("column"))),
            max(0, to_int(json_error.get("position"))),
            max(0, to_int(json_error.get("responseChars"))),
            bool(json_error.get("likelyTruncated")),
        )
    return text


def build_payload_diagnostics(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    process_instance_id = first_non_empty([
        payload.get("processInstanceId"),
        payload.get("procInsId"),
        payload.get("procInstanceId"),
        payload.get("procInstId"),
        payload.get("流程实例ID"),
        payload.get("流程实例Id"),
        payload.get("流程实例id"),
        payload.get("流程实例 ID"),
    ])
    source_inst_id = first_non_empty([
        payload.get("sourceFormInstId"),
        payload.get("sourceInstanceId"),
        payload.get("formInstId"),
        payload.get("formInstanceId"),
        payload.get("表单实例ID"),
        payload.get("表单唯一标识"),
    ])
    detail_url = first_non_empty([
        payload.get("processDetailUrl"),
        payload.get("detailUrl"),
        payload.get("流程详情页链接"),
        payload.get("流程详情链接"),
    ])
    keys = sorted([str(key) for key in payload.keys() if not str(key).startswith("_")])
    return {
        "payloadKeys": keys[:80],
        "hasProcessInstanceId": bool(str(payload.get("processInstanceId") or "").strip()),
        "hasProcessIdAlias": bool(process_instance_id),
        "processIdPreview": mask_identifier(process_instance_id) if process_instance_id else "",
        "hasSourceFormInstId": bool(str(payload.get("sourceFormInstId") or "").strip()),
        "hasSourceIdAlias": bool(source_inst_id),
        "sourceIdPreview": mask_identifier(source_inst_id) if source_inst_id else "",
        "hasProcessDetailUrl": bool(detail_url),
        "hasDocumentTitle": bool(str(payload.get("documentTitle") or payload.get("title") or payload.get("公文标题") or "").strip()),
        "hasBodyText": bool(str(payload.get("bodyText") or payload.get("content") or payload.get("正文") or "").strip()),
    }


def get_review_counters(payload: Dict[str, Any]) -> Tuple[int, int]:
    current_review_count = current_formal_review_count(payload)
    current_return_count = to_int(payload.get("aiReturnModifyCount") or payload.get("returnModifyCount"))
    return current_review_count + 1, current_return_count


def decide_route(red_count: Any, conclusion: str = "") -> str:
    if str(conclusion or "").strip() == "审查失败":
        return "manual_review"
    if to_int(red_count) > 0:
        return "return_to_drafter"
    return "pass_to_review"


def notify_formal_review_result(
    payload: Dict[str, Any],
    parsed: Dict[str, Any],
    route_decision: str,
    failed: bool,
) -> str:
    if payload.get("mode") != "formal":
        return ""
    if not env_bool("DINGTALK_NOTIFY_ENABLED", False):
        return ""
    try:
        recipients = select_notify_recipients(payload, route_decision, failed)
        if not recipients:
            return "DingTalk notify skipped: no recipients"
        title, content = build_notify_message(payload, parsed, route_decision, failed)
        send_dingtalk_work_notification(recipients, title, content, payload)
        return ""
    except Exception as err:
        return "DingTalk notify failed: " + safe_error(err)


def select_notify_recipients(payload: Dict[str, Any], route_decision: str, failed: bool) -> List[str]:
    trigger_user = extract_user_ids(payload.get("triggerUserId"))
    drafter_ids = extract_user_ids(payload.get("notifyDrafterUserId") or payload.get("drafterUserId"))
    reviewer_ids = extract_user_ids(payload.get("notifyReviewerUserIds") or payload.get("reviewerUserIds"))

    if route_decision == "manual_review":
        primary = reviewer_ids
    elif failed or route_decision == "return_to_drafter":
        primary = drafter_ids
    else:
        primary = reviewer_ids
    return unique_non_empty(primary + trigger_user)


def unique_non_empty(values: List[Any]) -> List[str]:
    result: List[str] = []
    for value in values:
        for user_id in extract_user_ids(value):
            if user_id and user_id not in result:
                result.append(user_id)
    return result


def build_notify_message(
    payload: Dict[str, Any],
    parsed: Dict[str, Any],
    route_decision: str,
    failed: bool,
) -> Tuple[str, str]:
    document_title = str(payload.get("documentTitle") or "未命名公文")
    document_type = str(payload.get("documentType") or "公文")
    conclusion = str(parsed.get("reviewConclusion") or ("待确认" if failed else ""))
    route_name = {
        "pass_to_review": "进入审核",
        "return_to_drafter": "退回拟稿人修改",
        "manual_review": "转人工审核",
    }.get(route_decision, route_decision or "待处理")
    title = "公文AI审查{}：{}".format("失败" if failed else "完成", document_title)
    lines = [
        "公文类型：{}".format(document_type),
        "审查结论：{}".format(conclusion),
        "后续流转：{}".format(route_name),
        "风险统计：红{} / 黄{} / 蓝{}".format(
            int(parsed.get("redCount") or 0),
            int(parsed.get("yellowCount") or 0),
            int(parsed.get("blueCount") or 0),
        ),
    ]
    risk_summary = str(parsed.get("riskSummary") or "").strip()
    if risk_summary:
        lines.append("风险摘要：{}".format(truncate_ai_context(risk_summary, 300)))
    detail_url = build_notify_detail_url(payload)
    if detail_url:
        lines.append("查看详情：{}".format(detail_url))
    lines.append("Request ID：{}".format(str(payload.get("requestId") or "")))
    return title, "\n".join(lines)


def send_dingtalk_work_notification(
    user_ids: List[str],
    title: str,
    content: str,
    payload: Dict[str, Any],
) -> None:
    agent_id = env_value("DINGTALK_NOTIFY_AGENT_ID", "")
    if not agent_id:
        raise ReviewError("DINGTALK_NOTIFY_AGENT_MISSING", "DINGTALK_NOTIFY_AGENT_ID is not configured")
    token = get_dingtalk_access_token()
    url = "https://oapi.dingtalk.com/topapi/message/corpconversation/asyncsend_v2?access_token={}".format(token)
    body = {
        "agent_id": try_parse_int(agent_id),
        "userid_list": ",".join(user_ids),
        "to_all_user": False,
        "msg": {
            "msgtype": "text",
            "text": {
                "content": title + "\n" + content,
            },
        },
    }
    last_error: Optional[Exception] = None
    for attempt in range(2):
        try:
            resp = http_post(url, json_body=body, timeout_seconds=DINGTALK_NOTIFY_TIMEOUT_SECONDS)
            if resp.status_code >= 400:
                raise ReviewError("DINGTALK_NOTIFY_HTTP_ERROR", "DingTalk notify HTTP {}".format(resp.status_code))
            data = resp.json()
            errcode = data.get("errcode")
            if errcode not in (None, 0, "0"):
                raise ReviewError("DINGTALK_NOTIFY_FAILED", "DingTalk notify failed: {}".format(data.get("errmsg") or errcode))
            return
        except Exception as exc:
            last_error = exc
            if attempt == 0:
                time.sleep(1)
                continue
    if isinstance(last_error, ReviewError):
        raise last_error
    raise ReviewError("DINGTALK_NOTIFY_FAILED", "DingTalk notify failed") from last_error


def try_parse_int(value: str) -> Any:
    try:
        return int(value)
    except (TypeError, ValueError):
        return value


def get_form_config(payload: Dict[str, Any]) -> Dict[str, str]:
    form_uuid = str(payload.get("sourceFormUuid") or "").strip()
    if form_uuid in FORM_FIELD_MAPS:
        return runtime_form_config(form_uuid, FORM_FIELD_MAPS[form_uuid], payload)
    document_type = str(payload.get("documentType") or "")
    form_uuid = form_uuid_for_document_type(document_type)
    if form_uuid in FORM_FIELD_MAPS:
        return runtime_form_config(form_uuid, FORM_FIELD_MAPS[form_uuid], payload)
    raise ReviewError("UNKNOWN_FORM", "Unsupported source form")


def runtime_form_config(form_uuid: str, fields: Dict[str, str], payload: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    resolved = dict(fields or {})
    diagnostics_field_id = resolve_form_flow_diagnostics_field_id(form_uuid, resolved)
    if diagnostics_field_id:
        resolved["flowDiagnostics"] = diagnostics_field_id
    decision_items_field_id = resolve_decision_items_field_id(payload or {}, resolved)
    if decision_items_field_id:
        resolved["decisionItems"] = decision_items_field_id
    decision_level_field_id = resolve_decision_level_field_id(payload or {}, resolved)
    if decision_level_field_id:
        resolved["decisionLevel"] = decision_level_field_id
    detail_count_field_id = resolve_ai_risk_detail_count_field_id(form_uuid, resolved, payload or {})
    if detail_count_field_id:
        resolved["aiRiskDetailCount"] = detail_count_field_id
    risk_stats_field_id = resolve_risk_stats_field_id(form_uuid, resolved, payload or {})
    if risk_stats_field_id:
        resolved["riskStats"] = risk_stats_field_id
    return resolved


def resolve_form_flow_diagnostics_field_id(form_uuid: str, fields: Dict[str, str]) -> str:
    env_by_form = {
        REQUEST_FORM_UUID: REQUEST_FLOW_DIAGNOSTICS_FIELD_ENV,
        NOTICE_FORM_UUID: NOTICE_FLOW_DIAGNOSTICS_FIELD_ENV,
        REPORT_FORM_UUID: REPORT_FLOW_DIAGNOSTICS_FIELD_ENV,
        BRIEFING_FORM_UUID: BRIEFING_FLOW_DIAGNOSTICS_FIELD_ENV,
        MEETING_MINUTES_FORM_UUID: MEETING_MINUTES_FLOW_DIAGNOSTICS_FIELD_ENV,
    }
    return first_non_empty([
        env_value(env_by_form.get(form_uuid, ""), ""),
        fields.get("flowDiagnostics"),
        env_value(FLOW_DIAGNOSTICS_FIELD_ENV, ""),
    ])


def resolve_ai_risk_detail_count_field_id(
    form_uuid: str,
    fields: Dict[str, str],
    payload: Dict[str, Any],
) -> str:
    payload_value = first_non_empty([
        payload.get("aiRiskDetailCountFieldId"),
        payload.get("riskDetailCountFieldId"),
        payload.get("detailCountFieldId"),
    ])
    env_names = []
    if form_uuid == REQUEST_FORM_UUID:
        env_names.append(REQUEST_AI_RISK_DETAIL_COUNT_FIELD_ENV)
    elif form_uuid == NOTICE_FORM_UUID:
        env_names.append(NOTICE_AI_RISK_DETAIL_COUNT_FIELD_ENV)
    env_names.append(AI_RISK_DETAIL_COUNT_FIELD_ENV)
    env_value_candidates = [env_value(name, "") for name in env_names]
    return first_non_empty([payload_value, fields.get("aiRiskDetailCount")] + env_value_candidates)


def resolve_risk_stats_field_id(
    form_uuid: str,
    fields: Dict[str, str],
    payload: Dict[str, Any],
) -> str:
    payload_value = first_non_empty([
        payload.get("riskStatsFieldId"),
        payload.get("riskStatisticFieldId"),
        payload.get("riskStatisticsFieldId"),
    ])
    env_names = []
    if form_uuid == REQUEST_FORM_UUID:
        env_names.append(REQUEST_RISK_STATS_FIELD_ENV)
    elif form_uuid == NOTICE_FORM_UUID:
        env_names.append(NOTICE_RISK_STATS_FIELD_ENV)
    env_names.append(RISK_STATS_FIELD_ENV)
    env_value_candidates = [env_value(name, "") for name in env_names]
    return first_non_empty([payload_value, fields.get("riskStats")] + env_value_candidates)


def build_formal_processing_form_data(payload: Dict[str, Any], review_count: int) -> Tuple[Dict[str, Any], bool]:
    fields = get_form_config(payload)
    form_data = {
        fields["status"]: "审查中",
        fields["reviewCount"]: review_count,
    }
    ignore_empty = True
    if review_count > 1:
        reset_detail_rows = build_formal_reset_detail_rows(payload, fields)
        reset_data = {
            fields["conclusion"]: "",
            fields["riskSummary"]: "",
            **({fields["riskStats"]: ""} if fields.get("riskStats") else {}),
            fields["redCount"]: 0,
            fields["yellowCount"]: 0,
            fields["blueCount"]: 0,
            fields["reviewTime"]: "",
            fields["recordId"]: "",
            fields["detailTable"]: reset_detail_rows,
        }
        if fields.get("aiRiskDetailCount"):
            reset_data[fields["aiRiskDetailCount"]] = 0
        form_data.update(reset_data)
        ignore_empty = False
    return form_data, ignore_empty


def build_formal_reset_detail_rows(payload: Dict[str, Any], fields: Dict[str, str]) -> List[Dict[str, Any]]:
    rows = source_ai_detail_rows_for_reset(payload, fields)
    if not rows:
        return []
    return build_subtable_clear_identity_rows(rows, str(fields.get("detailTable") or ""))


def source_ai_detail_rows_for_reset(payload: Dict[str, Any], fields: Dict[str, str]) -> List[Any]:
    rows = payload.get("_sourceAiDetailRows")
    if isinstance(rows, list):
        return rows
    state = payload.get("_sourceAiWritebackState")
    if isinstance(state, dict) and isinstance(state.get("detailTable"), list):
        payload["_sourceAiDetailRows"] = state.get("detailTable")
        return state.get("detailTable") or []
    source_form_data = payload.get("_sourceFormData")
    detail_table_id = fields.get("detailTable")
    if isinstance(source_form_data, dict) and detail_table_id and isinstance(source_form_data.get(detail_table_id), list):
        payload["_sourceAiDetailRows"] = source_form_data.get(detail_table_id)
        return source_form_data.get(detail_table_id) or []
    try:
        form_inst_id = resolve_source_form_instance_id_for_writeback(payload)
        source_instance = fetch_dingtalk_yida_form_instance_by_id(payload, form_inst_id)
        form_data = extract_source_form_data(source_instance, fields)
        apply_source_ai_writeback_state(payload, form_data)
        rows = payload.get("_sourceAiDetailRows")
        if isinstance(rows, list):
            return rows
    except Exception as exc:
        payload.setdefault("_warnings", []).append(
            "source AI detail rows prefetch skipped: {}".format(safe_error(exc, 500))
        )
    return []


def mark_formal_processing(payload: Dict[str, Any], review_count: int) -> Dict[str, Any]:
    form_data, ignore_empty = build_formal_processing_form_data(payload, review_count)
    update_source_record(payload, form_data, ignore_empty=ignore_empty)
    return form_data


def safe_mark_formal_processing(payload: Dict[str, Any], review_count: int) -> str:
    try:
        resolve_source_form_instance_id_for_writeback(payload)
        payload["_formalResetPrepareDetail"] = build_formal_reset_prepare_detail(payload, review_count)
        mark_formal_processing(payload, review_count)
        payload["_formalResetApiDone"] = True
        payload["_formalResetApiDetail"] = build_formal_reset_api_detail(payload, review_count)
        verify_formal_processing_writeback(payload, review_count)
        return ""
    except Exception as err:
        error_code = getattr(err, "code", "")
        if error_code == "FORMAL_RESET_VERIFY_FAILED" or payload.get("_formalResetApiDone"):
            payload["_formalResetFailureCode"] = "FORMAL_RESET_VERIFY_FAILED"
        else:
            payload["_formalResetFailureCode"] = "FORMAL_RESET_FAILED"
        detail = getattr(err, "detail", None)
        if isinstance(detail, dict) and not payload.get("_formalResetVerifyDetail"):
            payload["_formalResetVerifyDetail"] = detail
        if not payload.get("_formalResetPrepareDetail"):
            try:
                payload["_formalResetPrepareDetail"] = build_formal_reset_prepare_detail(payload, review_count)
            except Exception:
                pass
        return "processing writeback skipped: " + safe_error(err, 500)


def build_formal_reset_prepare_detail(payload: Dict[str, Any], review_count: int) -> Dict[str, Any]:
    form_data, _ignore_empty = build_formal_processing_form_data(payload, review_count)
    fields = get_form_config(payload)
    has_subtable_update = bool(fields.get("detailTable") in form_data)
    return {
        "sourceFormUuid": mask_identifier(str(payload.get("sourceFormUuid") or payload.get("formUuid") or "")),
        "sourceFormInstId": mask_identifier(str(payload.get("sourceFormInstId") or payload.get("formInstId") or "")),
        "processInstanceId": mask_identifier(str(payload.get("processInstanceId") or payload.get("procInstId") or "")),
        "sourceFormInstIdEqualsProcessInstanceId": source_form_inst_id_equals_process_instance_id(payload),
        "sourceFormInstIdSource": source_form_inst_id_log_source(payload),
        "documentNo": mask_identifier(str(payload.get("documentNo") or "")),
        "documentNoSource": document_no_log_source(payload),
        "previousDocumentNo": mask_identifier(str(payload.get("_previousDocumentNo") or "")),
        "previousDocumentNoSource": str(payload.get("_previousDocumentNoSource") or ""),
        "currentReviewCount": current_formal_review_count(payload),
        "reviewCount": review_count,
        "mainUpdateApi": "/v2.0/yida/forms/instances",
        "subTableUpdateApi": "/v2.0/yida/forms/updateSubTable" if has_subtable_update else "",
        "hasSubTableUpdate": has_subtable_update,
        "aiRiskDetailCount": 0 if fields.get("aiRiskDetailCount") else "",
        "subTableHiddenWhenEmpty": True,
        "fieldKeys": formal_reset_logical_field_keys(payload, form_data),
    }


def build_formal_reset_api_detail(payload: Dict[str, Any], review_count: int) -> Dict[str, Any]:
    detail = build_formal_reset_prepare_detail(payload, review_count)
    detail["sourceFormInstId"] = mask_identifier(str(payload.get("sourceFormInstId") or payload.get("formInstId") or ""))
    detail["apiResult"] = "success"
    return detail


def formal_reset_logical_field_keys(payload: Dict[str, Any], form_data: Dict[str, Any]) -> List[str]:
    try:
        fields = get_form_config(payload)
    except Exception:
        return sorted([str(key) for key in form_data.keys()])
    field_to_key = {field_id: key for key, field_id in fields.items() if isinstance(field_id, str)}
    return [field_to_key.get(str(field_id), str(field_id)) for field_id in form_data.keys()]


def verify_formal_processing_writeback(payload: Dict[str, Any], review_count: int) -> Dict[str, Any]:
    if not env_bool("YIDA_WRITE_ENABLED", True):
        detail = build_formal_reset_verify_detail(payload, review_count, {}, [])
        detail["verificationSkipped"] = "YIDA_WRITE_ENABLED=false"
        payload["_formalResetVerifyDetail"] = detail
        return detail

    form_inst_id = resolve_source_form_instance_id_for_writeback(payload)
    source_instance = fetch_dingtalk_yida_form_instance_by_id(payload, form_inst_id)
    fields = get_form_config(payload)
    form_data = extract_source_form_data(source_instance, fields)
    if not form_data:
        raise_formal_reset_verify_failed(payload, review_count, {}, ["source form data was empty after reset"])

    mismatches = formal_reset_mismatches(fields, form_data, review_count)
    if mismatches:
        raise_formal_reset_verify_failed(payload, review_count, form_data, mismatches)

    detail = build_formal_reset_verify_detail(payload, review_count, form_data, [])
    payload["_formalResetVerifyDetail"] = detail
    return detail


def raise_formal_reset_verify_failed(
    payload: Dict[str, Any],
    review_count: int,
    form_data: Dict[str, Any],
    mismatches: List[str],
) -> None:
    detail = build_formal_reset_verify_detail(payload, review_count, form_data, mismatches)
    payload["_formalResetVerifyDetail"] = detail
    error = ReviewError(
        "FORMAL_RESET_VERIFY_FAILED",
        "formal reset writeback verification failed: " + "; ".join(mismatches),
    )
    setattr(error, "detail", detail)
    raise error


def formal_reset_mismatches(fields: Dict[str, str], form_data: Dict[str, Any], review_count: int) -> List[str]:
    mismatches: List[str] = []
    status = simple_text_value(form_data.get(fields["status"]))
    if status != "审查中":
        mismatches.append("AI review status expected 审查中 but was {}".format(status or "<empty>"))
    actual_review_count = to_int(form_data.get(fields["reviewCount"]))
    if actual_review_count != review_count:
        mismatches.append("AI review count expected {} but was {}".format(review_count, actual_review_count))
    if review_count > 1:
        for key in ("conclusion", "riskSummary", "recordId"):
            if formal_reset_value_has_visible_content(form_data.get(fields[key])):
                mismatches.append("{} was not cleared".format(key))
        if formal_reset_review_time_has_content(form_data.get(fields["reviewTime"])):
            mismatches.append("reviewTime was not cleared")
        for key in ("redCount", "yellowCount", "blueCount"):
            actual = to_int(form_data.get(fields[key]))
            if actual != 0:
                mismatches.append("{} expected 0 but was {}".format(key, actual))
        if fields.get("aiRiskDetailCount"):
            actual_detail_count = to_int(form_data.get(fields["aiRiskDetailCount"]))
            if actual_detail_count != 0:
                mismatches.append("aiRiskDetailCount expected 0 but was {}".format(actual_detail_count))
        if formal_reset_detail_table_has_visible_content(form_data.get(fields["detailTable"]), fields):
            detail_rows = formal_reset_table_row_count(form_data.get(fields["detailTable"]))
            mismatches.append("detailTable expected no visible content but had content in {} rows".format(detail_rows))
    return mismatches


def build_formal_reset_verify_detail(
    payload: Dict[str, Any],
    review_count: int,
    form_data: Dict[str, Any],
    mismatches: List[str],
) -> Dict[str, Any]:
    fields = get_form_config(payload)
    return {
        "sourceFormUuid": mask_identifier(str(payload.get("sourceFormUuid") or payload.get("formUuid") or "")),
        "sourceFormInstId": mask_identifier(str(payload.get("sourceFormInstId") or payload.get("formInstId") or "")),
        "processInstanceId": mask_identifier(str(payload.get("processInstanceId") or payload.get("procInstId") or "")),
        "sourceFormInstIdEqualsProcessInstanceId": source_form_inst_id_equals_process_instance_id(payload),
        "sourceFormInstIdSource": source_form_inst_id_log_source(payload),
        "documentNo": mask_identifier(str(payload.get("documentNo") or "")),
        "documentNoSource": document_no_log_source(payload),
        "previousDocumentNo": mask_identifier(str(payload.get("_previousDocumentNo") or "")),
        "previousDocumentNoSource": str(payload.get("_previousDocumentNoSource") or ""),
        "currentReviewCount": current_formal_review_count(payload),
        "reviewCount": review_count,
        "expected": formal_reset_expected_summary(review_count),
        "actual": formal_reset_actual_summary(fields, form_data),
        "mismatches": mismatches,
    }


def source_form_inst_id_log_source(payload: Dict[str, Any]) -> str:
    if not str(payload.get("sourceFormInstId") or payload.get("formInstId") or "").strip():
        return ""
    return str(payload.get("sourceFormInstIdSource") or "payload")


def formal_reset_expected_summary(review_count: int) -> Dict[str, Any]:
    summary: Dict[str, Any] = {
        "status": "审查中",
        "reviewCount": review_count,
    }
    if review_count > 1:
        summary.update({
            "conclusion": "",
            "riskSummaryHasContent": False,
            "redCount": 0,
            "yellowCount": 0,
            "blueCount": 0,
            "reviewTimeHasContent": False,
            "recordId": "",
            "aiRiskDetailCount": 0,
            "detailTableRows": "any",
            "detailTableHasVisibleContent": False,
        })
    return summary


def formal_reset_actual_summary(fields: Dict[str, str], form_data: Dict[str, Any]) -> Dict[str, Any]:
    if not form_data:
        return {}
    record_id = simple_text_value(form_data.get(fields["recordId"]))
    summary = {
        "status": simple_text_value(form_data.get(fields["status"])),
        "reviewCount": to_int(form_data.get(fields["reviewCount"])),
        "conclusion": simple_text_value(form_data.get(fields["conclusion"])),
        "riskSummaryHasContent": formal_reset_value_has_visible_content(form_data.get(fields["riskSummary"])),
        "redCount": to_int(form_data.get(fields["redCount"])),
        "yellowCount": to_int(form_data.get(fields["yellowCount"])),
        "blueCount": to_int(form_data.get(fields["blueCount"])),
        "reviewTimeHasContent": formal_reset_review_time_has_content(form_data.get(fields["reviewTime"])),
        "recordId": mask_identifier(record_id) if record_id else "",
        "detailTableRows": formal_reset_table_row_count(form_data.get(fields["detailTable"])),
        "detailTableHasVisibleContent": formal_reset_detail_table_has_visible_content(form_data.get(fields["detailTable"]), fields),
    }
    if fields.get("aiRiskDetailCount"):
        summary["aiRiskDetailCount"] = to_int(form_data.get(fields["aiRiskDetailCount"]))
    return summary


def formal_reset_value_has_visible_content(value: Any) -> bool:
    if isinstance(value, (list, tuple, set, dict)):
        return value_has_content(value)
    return bool(simple_text_value(value))


def formal_reset_review_time_has_content(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, (int, float)):
        return int(value) != 0
    text = simple_text_value(value)
    if not text:
        return False
    return to_int(text) != 0 or not re.fullmatch(r"0+", text)


def formal_reset_table_row_count(value: Any) -> int:
    if isinstance(value, list):
        return len(value)
    if not value_has_content(value):
        return 0
    return 1


def formal_reset_detail_table_has_visible_content(value: Any, fields: Dict[str, str]) -> bool:
    if not value_has_content(value):
        return False
    rows = value if isinstance(value, list) else [value]
    for row in rows:
        if formal_reset_detail_row_has_visible_content(row, fields):
            return True
    return False


def formal_reset_detail_row_has_visible_content(row: Any, fields: Dict[str, str]) -> bool:
    return review_detail_has_business_content(row, fields)


def formal_reset_detail_content_keys(fields: Dict[str, str]) -> set:
    return review_detail_business_keys(fields)


def formal_reset_detail_row_identity_key(key: str) -> bool:
    if key in {
        "id",
        "rowId",
        "row_id",
        "formInstId",
        "formInstanceId",
        "instanceId",
        "uuid",
        "dataId",
        "data_id",
        "$id",
    }:
        return True
    return key.startswith("_") or key.startswith("$")


def formal_reset_cell_has_visible_content(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (int, float)):
        return True
    if isinstance(value, list):
        return any(formal_reset_cell_has_visible_content(item) for item in value)
    if isinstance(value, dict):
        text = simple_text_value(value)
        if text:
            return True
        return any(formal_reset_cell_has_visible_content(item) for item in value.values())
    return bool(value)


def update_formal_success(
    payload: Dict[str, Any],
    parsed: Dict[str, Any],
    record_id: str,
    now_ms: int,
    review_count: int,
    return_modify_count: int,
    decision_item_result: Optional[Dict[str, Any]] = None,
) -> str:
    fields = get_form_config(payload)
    details = normalize_parsed_review_details(parsed)
    detail_rows = build_source_detail_rows(details, fields)
    if detail_rows:
        detail_rows = merge_existing_detail_row_identity(detail_rows, payload.get("_sourceAiDetailRows"), fields)
    ai_risk_detail_count = len(details)
    form_data = {
        fields["status"]: "审查完成",
        fields["conclusion"]: parsed["reviewConclusion"],
        fields["riskSummary"]: parsed["riskSummary"],
        fields["redCount"]: parsed["redCount"],
        fields["yellowCount"]: parsed["yellowCount"],
        fields["blueCount"]: parsed["blueCount"],
        fields["reviewTime"]: now_ms,
        fields["recordId"]: record_id,
        fields["reviewCount"]: review_count,
        fields["returnModifyCount"]: return_modify_count,
        fields["detailTable"]: detail_rows,
    }
    if fields.get("riskStats"):
        form_data[fields["riskStats"]] = ensure_risk_stats_text(parsed)
    if fields.get("aiRiskDetailCount"):
        form_data[fields["aiRiskDetailCount"]] = ai_risk_detail_count
    if payload.get("_summaryGeneratedByAi"):
        source_fields = get_source_field_config(payload)
        summary_field = source_fields.get("summary")
        if summary_field and str(payload.get("summary") or "").strip():
            form_data[summary_field] = str(payload.get("summary") or "").strip()
    decision_result = current_decision_item_result(payload, decision_item_result)
    merge_decision_item_into_main_form_payload(payload, fields, form_data, decision_result)
    log_background(str(payload.get("requestId") or "unknown"), "running", "main_form_final_writeback_start", {
        "fieldCount": len(form_data),
        "hasDecisionCategory": bool(decision_item_values(decision_result)),
        "hasDecisionLevel": bool(decision_level_value(decision_result)),
    })
    update_source_record(payload, form_data)
    record_source_diagnostics_writeback(payload, ai_risk_detail_count)
    log_background(str(payload.get("requestId") or "unknown"), "running", "main_form_final_writeback_success", {
        "fieldCount": len(form_data),
    })
    return ""


def update_formal_failure(payload: Dict[str, Any], parsed: Dict[str, Any], review_count: int, return_modify_count: int) -> str:
    fields = get_form_config(payload)
    normalize_parsed_review_details(parsed)
    form_data = {
        fields["status"]: "审查失败",
        fields["conclusion"]: "待确认",
        fields["riskSummary"]: parsed["riskSummary"],
        fields["redCount"]: 0,
        fields["yellowCount"]: 0,
        fields["blueCount"]: 0,
        fields["reviewTime"]: current_time_ms(),
        fields["reviewCount"]: review_count,
        fields["returnModifyCount"]: return_modify_count,
        fields["detailTable"]: [],
    }
    if fields.get("riskStats"):
        form_data[fields["riskStats"]] = ensure_risk_stats_text(parsed)
    if fields.get("aiRiskDetailCount"):
        form_data[fields["aiRiskDetailCount"]] = 0
    update_source_record(payload, form_data)
    record_source_diagnostics_writeback(payload, 0)
    return ""


def current_decision_item_result(
    payload: Dict[str, Any],
    explicit: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if isinstance(explicit, dict):
        return explicit
    stored = (payload or {}).get("_decisionItemResult")
    return stored if isinstance(stored, dict) else {}


def merge_decision_item_into_main_form_payload(
    payload: Dict[str, Any],
    fields: Dict[str, str],
    form_data: Dict[str, Any],
    decision_item_result: Dict[str, Any],
) -> None:
    category_values = decision_item_values(decision_item_result)
    if not category_values:
        log_background(str((payload or {}).get("requestId") or "unknown"), "running", "decision_item_writeback_skipped", {
            "reason": "no_valid_decision_item",
        })
    else:
        field_id = resolve_decision_items_field_id(payload, fields)
        if not field_id:
            log_background(str((payload or {}).get("requestId") or "unknown"), "warning", "decision_item_writeback_skipped", {
                "reason": "field_id_missing",
            })
        else:
            form_data[field_id] = decision_category_writeback_value(field_id, category_values)
            log_background(str((payload or {}).get("requestId") or "unknown"), "running", "decision_item_writeback_merged_into_success_payload", {
                "fieldId": field_id,
                "primaryCategory": decision_item_primary_value(decision_item_result),
                "categoryNames": category_values,
            })

    decision_level = decision_level_value(decision_item_result)
    if not decision_level:
        log_background(str((payload or {}).get("requestId") or "unknown"), "running", "decision_level_writeback_skipped", {
            "reason": "no_valid_decision_level",
        })
        return
    level_field_id = resolve_decision_level_field_id(payload, fields)
    if not level_field_id:
        log_background(str((payload or {}).get("requestId") or "unknown"), "running", "decision_level_writeback_skipped", {
            "reason": "field_id_missing",
        })
        return
    form_data[level_field_id] = decision_level
    log_background(str((payload or {}).get("requestId") or "unknown"), "running", "decision_level_writeback_merged_into_success_payload", {
        "fieldId": level_field_id,
        "decisionLevel": decision_level,
    })


def resolve_decision_items_field_id(payload: Dict[str, Any], fields: Optional[Dict[str, str]] = None) -> str:
    form_uuid = str((payload or {}).get("sourceFormUuid") or (payload or {}).get("formUuid") or "").strip()
    env_names = []
    if form_uuid == REQUEST_FORM_UUID:
        env_names.append(YIDA_REQUEST_DECISION_ITEMS_FIELD_ENV)
    elif form_uuid == NOTICE_FORM_UUID:
        env_names.append(YIDA_NOTICE_DECISION_ITEMS_FIELD_ENV)
    env_names.append(YIDA_DECISION_ITEMS_FIELD_ENV)
    return first_non_empty([
        (payload or {}).get("decisionItemsFieldId"),
        (payload or {}).get("decisionItemFieldId"),
        [env_value(name, "") for name in env_names],
        (fields or {}).get("decisionItems"),
        DECISION_ITEM_SOURCE_FIELD_DEFAULT,
    ])


def resolve_decision_level_field_id(payload: Dict[str, Any], fields: Optional[Dict[str, str]] = None) -> str:
    form_uuid = str((payload or {}).get("sourceFormUuid") or (payload or {}).get("formUuid") or "").strip()
    env_names = []
    if form_uuid == REQUEST_FORM_UUID:
        env_names.append(YIDA_REQUEST_DECISION_LEVEL_FIELD_ENV)
    elif form_uuid == NOTICE_FORM_UUID:
        env_names.append(YIDA_NOTICE_DECISION_LEVEL_FIELD_ENV)
    env_names.append(YIDA_DECISION_LEVEL_FIELD_ENV)
    return first_non_empty([
        (payload or {}).get("decisionLevelFieldId"),
        (payload or {}).get("decisionItemLevelFieldId"),
        [env_value(name, "") for name in env_names],
        (fields or {}).get("decisionLevel"),
    ])


def decision_category_writeback_value(field_id: str, values: List[str]) -> Any:
    categories = unique_strings(values)[:3]
    if not categories:
        return ""
    field_text = str(field_id or "")
    if field_text.startswith(("multiSelectField_", "checkboxField_")):
        return categories
    return categories[0]


def decision_item_primary_value(result: Dict[str, Any]) -> str:
    if not isinstance(result, dict) or not result.get("success"):
        return ""
    primary = normalize_decision_item_name(result.get("primaryCategory") or result.get("primaryItem"))
    if primary in DECISION_ITEM_OPTIONS:
        return primary
    primary_item = select_primary_decision_item(list(result.get("decisionItems") or []))
    return str(primary_item.get("item") or "").strip()


def decision_item_values(result: Dict[str, Any]) -> List[str]:
    if not isinstance(result, dict) or not result.get("success"):
        return []
    values: List[str] = []
    source_values = result.get("categoryNames")
    if not isinstance(source_values, list):
        source_values = [(item or {}).get("item") for item in result.get("decisionItems") or []]
    for value in source_values:
        name = normalize_decision_item_name(value)
        if name in DECISION_ITEM_OPTIONS and name not in values:
            values.append(name)
    return values


def decision_level_value(result: Dict[str, Any]) -> str:
    if not isinstance(result, dict) or not result.get("success"):
        return ""
    level = normalize_decision_level_name(result.get("decisionLevel"))
    return level if level in DECISION_LEVEL_OPTIONS else ""


def merge_review_record_decision_fields(
    payload: Dict[str, Any],
    form_data: Dict[str, Any],
    decision_item_result: Dict[str, Any],
) -> None:
    if not isinstance(decision_item_result, dict) or not decision_item_result.get("enabled"):
        return
    values = build_review_record_decision_values(decision_item_result)
    merged_fields = []
    for key, value in values.items():
        field_id = resolve_review_record_decision_field_id(key)
        if not field_id:
            continue
        form_data[field_id] = value
        merged_fields.append(key)
    if merged_fields:
        log_background(str((payload or {}).get("requestId") or "unknown"), "running", "review_record_decision_fields_merged", {
            "fields": merged_fields,
        })


def build_review_record_decision_values(result: Dict[str, Any]) -> Dict[str, Any]:
    items = list(result.get("decisionItems") or []) if result.get("success") else []
    item_values = decision_item_values(result)
    confidence_text = format_decision_confidence_text(items)
    basis_text = format_decision_basis_text(items)
    need_manual = "是" if bool(result.get("manualReviewRequired") or result.get("needManualConfirm")) or not result.get("success") else "否"
    summary = format_decision_summary_text(result)
    return {
        "decisionItems": item_values,
        "decisionLevel": decision_level_value(result),
        "decisionConfidence": confidence_text,
        "decisionBasis": basis_text,
        "decisionNeedManual": need_manual,
        "decisionSummary": summary,
    }


def resolve_review_record_decision_field_id(key: str) -> str:
    env_map = {
        "decisionItems": REVIEW_RECORD_DECISION_ITEMS_FIELD_ENV,
        "decisionConfidence": REVIEW_RECORD_DECISION_CONFIDENCE_FIELD_ENV,
        "decisionBasis": REVIEW_RECORD_DECISION_BASIS_FIELD_ENV,
        "decisionNeedManual": REVIEW_RECORD_DECISION_NEED_MANUAL_FIELD_ENV,
        "decisionSummary": REVIEW_RECORD_DECISION_SUMMARY_FIELD_ENV,
        "decisionLevel": REVIEW_RECORD_DECISION_LEVEL_FIELD_ENV,
    }
    return first_non_empty([
        env_value(env_map.get(key, ""), "") if env_map.get(key) else "",
        REVIEW_RECORD_FIELDS.get(key),
    ])


def format_decision_confidence_text(items: List[Dict[str, Any]]) -> str:
    lines = []
    for item in items:
        name = str((item or {}).get("item") or "").strip()
        if not name:
            continue
        confidence = normalize_decision_confidence((item or {}).get("confidence"))
        lines.append("{}: {:.2f}".format(name, confidence))
    return "\n".join(lines)


def format_decision_basis_text(items: List[Dict[str, Any]]) -> str:
    lines = []
    for item in items:
        name = str((item or {}).get("item") or "").strip()
        basis = normalize_decision_text((item or {}).get("basis"))
        if name and basis:
            lines.append("{}: {}".format(name, basis))
    return "\n".join(lines)


def format_decision_summary_text(result: Dict[str, Any]) -> str:
    if result.get("success"):
        lines = []
        business_substance = normalize_decision_text(result.get("businessSubstance"))
        if business_substance:
            lines.append("业务实质：{}".format(business_substance))
        primary_category = decision_item_primary_value(result)
        if primary_category:
            lines.append("主分类：{}".format(primary_category))
        decision_level = decision_level_value(result)
        if decision_level:
            lines.append("事项决策级别：{}".format(decision_level))
        decision_level_reason = normalize_decision_text(result.get("decisionLevelReason"))
        if decision_level_reason:
            lines.append("级别依据：{}".format(decision_level_reason))
        finance_reason = normalize_decision_text(result.get("financeLabelReason"))
        if finance_reason:
            lines.append("财务与资金标签说明：{}".format(finance_reason))
        manual_reason = normalize_decision_text(result.get("manualReviewReason"))
        if manual_reason:
            lines.append("人工复核原因：{}".format(manual_reason))
        warnings = unique_strings(list(result.get("warnings") or []))
        if warnings:
            lines.append("提示：{}".format("；".join(warnings[:5])))
        summary = normalize_decision_text(result.get("summary")) or summarize_decision_items(list(result.get("decisionItems") or []))
        if summary:
            lines.insert(0, summary)
        return truncate_decision_text("\n".join(unique_strings(lines)), 1000)
    error_code = str(result.get("errorCode") or "DECISION_ITEM_FAILED")
    if result.get("skipped"):
        return "决策事项识别未执行：{}".format(error_code)
    return "决策事项识别失败，已降级为仅公文审查：{}".format(error_code)


def truncate_decision_text(value: Any, max_length: int) -> str:
    text = normalize_decision_text(value)
    if len(text) <= max_length:
        return text
    return text[:max_length - 14] + "...[truncated]"


def source_ai_has_existing_result(payload: Dict[str, Any]) -> bool:
    state = payload.get("_sourceAiWritebackState")
    if not isinstance(state, dict):
        return False
    for key in ("conclusion", "riskSummary", "riskStats", "recordId", "detailTable"):
        if value_has_content(state.get(key)):
            return True
    for key in ("redCount", "yellowCount", "blueCount", "aiRiskDetailCount"):
        if to_int(state.get(key)) > 0:
            return True
    return False


def merge_existing_detail_row_identity(
    rows: List[Dict[str, Any]],
    existing_rows: Any,
    fields: Dict[str, str],
) -> List[Dict[str, Any]]:
    if not isinstance(existing_rows, list) or not existing_rows:
        return rows
    detail_field_ids = {
        fields.get("detailIssueTitle"),
        fields.get("detailRiskLevel"),
        fields.get("detailRule"),
        fields.get("detailLocation"),
        fields.get("detailOriginalSnippet"),
        fields.get("detailDescription"),
        fields.get("detailSuggestion"),
        fields.get("detailHandleType"),
    }
    detail_field_ids = {item for item in detail_field_ids if item}
    identity_keys = {
        "id",
        "rowId",
        "row_id",
        "formInstId",
        "formInstanceId",
        "instanceId",
        "dataId",
        "data_id",
        "$id",
    }
    merged: List[Dict[str, Any]] = []
    for index, row in enumerate(rows):
        item = dict(row or {})
        existing = existing_rows[index] if index < len(existing_rows) and isinstance(existing_rows[index], dict) else {}
        for key, value in existing.items():
            if key in item or key in detail_field_ids:
                continue
            if key in identity_keys or key.startswith("_") or key.startswith("$"):
                item[key] = value
        merged.append(item)
    return merged


def build_source_detail_rows(details: List[Dict[str, str]], fields: Dict[str, str]) -> List[Dict[str, Any]]:
    rows = []
    for item in normalizeReviewDetails(details):
        row = {
            fields["detailIssueTitle"]: item.get("issueTitle", ""),
            fields["detailRiskLevel"]: formatRiskLevel(item.get("riskLevel", "")),
            fields["detailRule"]: item.get("rule", ""),
            fields["detailLocation"]: item.get("location", ""),
            fields["detailOriginalSnippet"]: "",
            fields["detailDescription"]: item.get("description", ""),
            fields["detailSuggestion"]: item.get("suggestion", ""),
            fields["detailHandleType"]: item.get("handleType", ""),
        }
        rows.append(row)
    return rows


def build_trial_review_result_update_data(
    payload: Dict[str, Any],
    parsed: Dict[str, Any],
    now_ms: int,
    status_text: str,
    review_count: int,
) -> Dict[str, Any]:
    fields = REVIEW_RECORD_FIELDS
    details = normalize_parsed_review_details(parsed)
    form_data: Dict[str, Any] = {
        fields["summary"]: str(parsed.get("documentSummary") or payload.get("summary") or ""),
        fields["reviewStatus"]: status_text,
        fields["reviewConclusion"]: parsed.get("reviewConclusion") or "待确认",
        fields["riskSummary"]: parsed.get("riskSummary") or "",
        fields["redCount"]: int(parsed.get("redCount") or 0),
        fields["yellowCount"]: int(parsed.get("yellowCount") or 0),
        fields["blueCount"]: int(parsed.get("blueCount") or 0),
        fields["reviewTime"]: now_ms,
        fields["reviewCount"]: review_count,
        fields["detailTable"]: build_record_detail_rows(details, fields),
    }
    if fields.get("aiRiskDetailCount"):
        form_data[fields["aiRiskDetailCount"]] = len(details)
    merge_review_record_decision_fields(
        payload,
        form_data,
        current_decision_item_result(payload),
    )
    return form_data


def update_trial_review_record(
    payload: Dict[str, Any],
    record_id: str,
    form_data: Dict[str, Any],
) -> None:
    if not env_bool("YIDA_WRITE_ENABLED", True):
        return
    if not record_id:
        raise ReviewError("PARAM_MISSING", "trial review recordId is required")
    app_type, user_id, system_token, access_token = dingtalk_yida_write_openapi_context(
        review_record_write_payload(payload)
    )
    write_data = dict(form_data or {})
    table_field_id = REVIEW_RECORD_FIELDS["detailTable"]
    has_subtable_update = table_field_id in write_data
    subtable_value = write_data.pop(table_field_id, None) if has_subtable_update else None
    if write_data:
        body = {
            "appType": app_type,
            "systemToken": system_token,
            "userId": user_id,
            "language": str(payload.get("language") or "zh_CN"),
            "formInstanceId": record_id,
            "useLatestVersion": True,
            "updateFormDataJson": json.dumps(write_data, ensure_ascii=False),
            "useAlias": False,
            "formUuid": REVIEW_RECORD_FORM_UUID,
        }
        dingtalk_yida_openapi_request(
            payload,
            "PUT",
            DINGTALK_YIDA_FORM_INSTANCE_UPDATE_URL,
            body,
            "updateTrialReviewRecord",
            access_token,
        )
    if has_subtable_update:
        body = {
            "updateFormDataJson": json.dumps({table_field_id: subtable_value or []}, ensure_ascii=False),
            "systemToken": system_token,
            "formInstanceId": record_id,
            "userId": user_id,
            "appType": app_type,
            "useLatestFormSchemaVersion": True,
            "tableFieldIds": table_field_id,
            "useAlias": False,
            "language": str(payload.get("language") or "zh_CN"),
            "noExecuteExpression": False,
        }
        dingtalk_yida_openapi_request(
            payload,
            "POST",
            DINGTALK_YIDA_FORM_SUBTABLE_UPDATE_URL,
            body,
            "updateTrialReviewRecordSubTable",
            access_token,
        )


def create_review_record(
    payload: Dict[str, Any],
    parsed: Dict[str, Any],
    now_ms: int,
    status_text: str,
    review_count: int,
    decision_item_result: Optional[Dict[str, Any]] = None,
) -> str:
    if not env_bool("YIDA_WRITE_ENABLED", True):
        return "DRY_RUN_" + str(payload.get("requestId") or "")

    fields = REVIEW_RECORD_FIELDS
    mode = payload.get("mode")
    is_formal = mode == "formal"
    details = normalize_parsed_review_details(parsed)
    form_config = get_form_config(payload) if is_formal else {"sourceForm": "公文AI试审工作台"}

    form_data = {
        fields["sourceType"]: "正式流程" if is_formal else "试审页面",
        fields["sourceForm"]: form_config.get("sourceForm", ""),
        fields["sourceFormUuid"]: str(payload.get("sourceFormUuid") or ""),
        fields["sourceInstanceId"]: str(payload.get("sourceFormInstId") or ""),
        fields["triggerType"]: "流程自动审查" if is_formal else "手动试审",
        fields["companyName"]: str(payload.get("companyName") or "四川长虹新网科技有限责任公司"),
        fields["documentType"]: str(payload.get("documentType") or ""),
        fields["documentTitle"]: str(payload.get("documentTitle") or ""),
        fields["summary"]: str(payload.get("summary") or ""),
        fields["documentNo"]: str(payload.get("documentNo") or ""),
        fields["reviewStatus"]: status_text,
        fields["reviewConclusion"]: parsed.get("reviewConclusion") or "待确认",
        fields["riskSummary"]: parsed.get("riskSummary") or "",
        fields["redCount"]: int(parsed.get("redCount") or 0),
        fields["yellowCount"]: int(parsed.get("yellowCount") or 0),
        fields["blueCount"]: int(parsed.get("blueCount") or 0),
        fields["reviewTime"]: now_ms,
        fields["reviewer"]: [payload.get("initiatorUserId") or payload.get("triggerUserId")]
        if payload.get("initiatorUserId") or payload.get("triggerUserId") else [],
        fields["initiatorDepartment"]: normalize_top_level_department(payload.get("initiatorDeptName")),
        fields["reviewCount"]: review_count,
        fields["isFormalProcess"]: "是" if is_formal else "否",
    }
    if not is_formal:
        form_data[fields["sourceInstanceId"]] = str(payload.get("requestId") or "")
    form_data[fields["detailTable"]] = build_record_detail_rows(details, fields)
    if fields.get("aiRiskDetailCount"):
        form_data[fields["aiRiskDetailCount"]] = len(details)
    merge_review_record_decision_fields(
        payload,
        form_data,
        current_decision_item_result(payload, decision_item_result),
    )

    missing_identity = []
    if not payload.get("initiatorUserId"):
        missing_identity.append("initiatorUserId")
    if not payload.get("initiatorDeptName"):
        missing_identity.append("initiatorDeptName")
    if missing_identity:
        log_background(str(payload.get("requestId") or "unknown"), "running", "review_record_initiator_incomplete", {
            "mode": mode,
            "missing": missing_identity,
            "sourceFormUuid": str(payload.get("sourceFormUuid") or ""),
        })

    data = dingtalk_yida_batch_save_form_instances(
        review_record_write_payload(payload),
        REVIEW_RECORD_FORM_UUID,
        [form_data],
        "createReviewRecord",
    )
    return extract_record_id(data)


def review_record_write_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Use the source document initiator as the Yida review-record creator."""
    creator_user_id = first_non_empty([
        payload.get("initiatorUserId"),
        payload.get("triggerUserId"),
    ])
    if not creator_user_id:
        return payload

    write_payload = dict(payload)
    write_payload["writeUserId"] = creator_user_id
    return write_payload


def build_record_detail_rows(details: List[Dict[str, str]], fields: Dict[str, str]) -> List[Dict[str, Any]]:
    rows = []
    for item in normalizeReviewDetails(details):
        rows.append({
            fields["detailIssueTitle"]: item.get("issueTitle", ""),
            fields["detailRiskLevel"]: formatRiskLevel(item.get("riskLevel", "")),
            fields["detailRule"]: item.get("rule", ""),
            fields["detailLocation"]: item.get("location", ""),
            fields["detailDescription"]: item.get("description", ""),
            fields["detailSuggestion"]: item.get("suggestion", ""),
            fields["detailHandleType"]: item.get("handleType", ""),
        })
    return rows


def dingtalk_yida_batch_save_form_instances(
    payload: Dict[str, Any],
    form_uuid: str,
    form_data_list: List[Dict[str, Any]],
    action: str,
) -> Dict[str, Any]:
    app_type, user_id, system_token, access_token = dingtalk_yida_write_openapi_context(payload)
    body = {
        "appType": app_type,
        "systemToken": system_token,
        "userId": user_id,
        "formUuid": form_uuid,
        "formDataJsonList": [json.dumps(item, ensure_ascii=False) for item in form_data_list],
        "asynchronousExecution": False,
        "keepRunningAfterException": False,
        "noExecuteExpression": False,
    }
    return dingtalk_yida_openapi_request(payload, "POST", DINGTALK_YIDA_FORM_BATCH_SAVE_URL, body, action, access_token)


def update_source_record(payload: Dict[str, Any], form_data: Dict[str, Any], ignore_empty: bool = True) -> None:
    if not env_bool("YIDA_WRITE_ENABLED", True):
        return

    dingtalk_yida_update_form_instance_data(
        payload,
        filter_source_writeback_fields(payload, form_data),
        "updateSourceRecord",
        ignore_empty=ignore_empty,
    )


def filter_source_writeback_fields(payload: Dict[str, Any], form_data: Dict[str, Any]) -> Dict[str, Any]:
    fields = get_form_config(payload)
    allowed = set()
    for key, value in fields.items():
        if key == "sourceForm":
            continue
        if isinstance(value, str) and value:
            allowed.add(value)
    if payload.get("_summaryGeneratedByAi"):
        try:
            source_fields = get_source_field_config(payload)
            summary_field = source_fields.get("summary")
            if summary_field:
                allowed.add(summary_field)
        except Exception:
            pass
    return {key: value for key, value in dict(form_data or {}).items() if key in allowed}


def dingtalk_yida_update_form_instance_data(
    payload: Dict[str, Any],
    form_data: Dict[str, Any],
    action: str,
    ignore_empty: bool = True,
) -> Dict[str, Any]:
    app_type, user_id, system_token, access_token = dingtalk_yida_write_openapi_context(payload)
    form_uuid = str(payload.get("sourceFormUuid") or payload.get("formUuid") or "").strip()
    if not form_uuid:
        raise ReviewError("PARAM_MISSING", "sourceFormUuid is required for official form writeback")
    form_inst_id = resolve_source_form_instance_id_for_writeback(payload)
    fields = get_form_config(payload)
    table_field_id = str(fields.get("detailTable") or "").strip()
    write_data = dict(form_data or {})
    has_subtable_update = bool(table_field_id and table_field_id in write_data)
    subtable_value = write_data.pop(table_field_id, None) if has_subtable_update else None
    result: Dict[str, Any] = {"success": True}

    if write_data:
        body = {
            "appType": app_type,
            "systemToken": system_token,
            "userId": user_id,
            "language": str(payload.get("language") or "zh_CN"),
            "formInstanceId": form_inst_id,
            "useLatestVersion": True,
            "updateFormDataJson": json.dumps(write_data, ensure_ascii=False),
            "useAlias": False,
            "formUuid": form_uuid,
        }
        result["main"] = dingtalk_yida_openapi_request(
            payload,
            "PUT",
            DINGTALK_YIDA_FORM_INSTANCE_UPDATE_URL,
            body,
            action,
            access_token,
        )

    if has_subtable_update:
        body = {
            "updateFormDataJson": json.dumps({table_field_id: subtable_value or []}, ensure_ascii=False),
            "systemToken": system_token,
            "formInstanceId": form_inst_id,
            "userId": user_id,
            "appType": app_type,
            "useLatestFormSchemaVersion": True,
            "tableFieldIds": table_field_id,
            "useAlias": False,
            "language": str(payload.get("language") or "zh_CN"),
            "noExecuteExpression": False,
        }
        result["subTable"] = dingtalk_yida_openapi_request(
            payload,
            "POST",
            DINGTALK_YIDA_FORM_SUBTABLE_UPDATE_URL,
            body,
            "{}SubTable".format(action),
            access_token,
        )

    if not write_data and not has_subtable_update:
        result["skipped"] = True
    return result


def execute_subtable_clear_smoke(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not env_bool("YIDA_WRITE_ENABLED", True):
        raise ReviewError("YIDA_WRITE_DISABLED", "YIDA_WRITE_ENABLED=false; subtable clear smoke cannot write")

    request_id = str(payload.get("requestId") or "")
    form_inst_id = resolve_subtable_clear_smoke_form_instance_id(payload)
    form_uuid = str(payload.get("sourceFormUuid") or payload.get("formUuid") or "").strip()
    if not form_uuid:
        raise ReviewError("PARAM_MISSING", "sourceFormUuid is required for subtable_clear_smoke")
    table_field_id = resolve_subtable_clear_smoke_table_field_id(payload)
    if not first_non_empty([payload.get("userId"), payload.get("operateUserId"), payload.get("triggerUserId")]):
        read_user_id = first_non_empty([payload.get("writeUserId"), env_value("YIDA_WRITE_USER_ID", "")])
        if read_user_id:
            payload["userId"] = read_user_id
    before_rows = fetch_subtable_clear_smoke_rows(payload, form_inst_id, table_field_id)
    before_count = len(before_rows)
    attempts: List[Dict[str, Any]] = []

    if before_count == 0:
        return build_subtable_clear_smoke_result(
            payload,
            request_id,
            True,
            "already_empty",
            before_count,
            0,
            attempts,
            "subtable was already empty",
        )

    for strategy in subtable_clear_smoke_strategies(before_rows, table_field_id):
        strategy_name = str(strategy.get("name") or "")
        attempt: Dict[str, Any] = {
            "strategy": strategy_name,
            "apiActions": [],
            "verifyAttempts": [],
        }
        try:
            for action in strategy.get("actions") or []:
                action_result = run_subtable_clear_smoke_action(
                    payload,
                    form_inst_id,
                    form_uuid,
                    table_field_id,
                    action,
                )
                attempt["apiActions"].append(action_result)
            verification = verify_subtable_clear_smoke_strategy(payload, form_inst_id, table_field_id)
            attempt["verifyAttempts"] = verification.get("attempts") or []
            attempt["finalRowCount"] = verification.get("rowCount")
            attempts.append(attempt)
            if to_int(verification.get("rowCount")) == 0:
                return build_subtable_clear_smoke_result(
                    payload,
                    request_id,
                    True,
                    strategy_name,
                    before_count,
                    0,
                    attempts,
                    "subtable clear smoke completed",
                )
        except Exception as err:
            attempt["errorCode"] = getattr(err, "code", err.__class__.__name__)
            attempt["errorMessage"] = safe_error(err, 500)
            attempts.append(attempt)

    final_count = attempts[-1].get("finalRowCount") if attempts else before_count
    if final_count is None:
        final_count = len(fetch_subtable_clear_smoke_rows(payload, form_inst_id, table_field_id))
    return build_subtable_clear_smoke_result(
        payload,
        request_id,
        False,
        "",
        before_count,
        to_int(final_count),
        attempts,
        "all subtable clear strategies failed",
    )


def build_subtable_clear_smoke_result(
    payload: Dict[str, Any],
    request_id: str,
    success: bool,
    winning_strategy: str,
    before_count: int,
    final_count: int,
    attempts: List[Dict[str, Any]],
    message: str,
) -> Dict[str, Any]:
    status = "completed" if success else "failed"
    return {
        "success": success,
        "status": status,
        "requestId": request_id,
        "codeVersion": CODE_VERSION,
        "message": message,
        "winningStrategy": winning_strategy,
        "beforeRowCount": before_count,
        "finalRowCount": final_count,
        "backgroundMode": False,
        "flowActionExecuted": False,
        "aiReviewExecuted": False,
        "reviewRecordWritten": False,
        "strategyAttempts": attempts,
        "apiAttempts": payload.get("_restartAttempts") or [],
    }


def execute_subtable_delete_rule_smoke(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not env_bool("YIDA_WRITE_ENABLED", True):
        raise ReviewError("YIDA_WRITE_DISABLED", "YIDA_WRITE_ENABLED=false; subtable delete rule smoke cannot write")

    request_id = str(payload.get("requestId") or "")
    form_inst_id = resolve_subtable_clear_smoke_form_instance_id(payload)
    form_uuid = str(payload.get("sourceFormUuid") or payload.get("formUuid") or "").strip()
    if not form_uuid:
        raise ReviewError("PARAM_MISSING", "sourceFormUuid is required for subtable_delete_rule_smoke")
    table_field_id = resolve_subtable_clear_smoke_table_field_id(payload)
    trigger_field_id = resolve_subtable_delete_rule_trigger_field_id(payload)
    if not first_non_empty([payload.get("userId"), payload.get("operateUserId"), payload.get("triggerUserId")]):
        read_user_id = first_non_empty([payload.get("writeUserId"), env_value("YIDA_WRITE_USER_ID", "")])
        if read_user_id:
            payload["userId"] = read_user_id

    before_rows = fetch_subtable_clear_smoke_rows(payload, form_inst_id, table_field_id)
    before_count = len(before_rows)
    trigger_value = str(payload.get("triggerFieldValue") or "__OPENYIDA_SUBTABLE_DELETE_RULE_SMOKE__{}__{}".format(
        request_id or "manual",
        current_time_ms(),
    ))
    trigger_result = dingtalk_yida_update_components_for_delete_rule_smoke(
        payload,
        form_inst_id,
        form_uuid,
        trigger_field_id,
        trigger_value,
    )
    verification = verify_subtable_clear_smoke_strategy(payload, form_inst_id, table_field_id)
    final_count = to_int(verification.get("rowCount"))
    success = final_count == 0
    return build_subtable_delete_rule_smoke_result(
        payload,
        request_id,
        success,
        before_count,
        final_count,
        trigger_field_id,
        trigger_value,
        trigger_result,
        verification.get("attempts") or [],
        "subtable delete business rule smoke completed" if success else "subtable delete business rule did not remove rows",
    )


def build_subtable_delete_rule_smoke_result(
    payload: Dict[str, Any],
    request_id: str,
    success: bool,
    before_count: int,
    final_count: int,
    trigger_field_id: str,
    trigger_value: str,
    trigger_result: Dict[str, Any],
    verify_attempts: List[Dict[str, Any]],
    message: str,
) -> Dict[str, Any]:
    return {
        "success": success,
        "status": "completed" if success else "failed",
        "requestId": request_id,
        "codeVersion": CODE_VERSION,
        "message": message,
        "beforeRowCount": before_count,
        "finalRowCount": final_count,
        "triggerFieldId": trigger_field_id,
        "triggerFieldValue": trigger_value,
        "ruleRequired": True,
        "expectedRule": "Configure a temporary Yida business association DELETE rule on document edit; this smoke only triggers and verifies it.",
        "triggerResult": trigger_result,
        "verifyAttempts": verify_attempts,
        "backgroundMode": False,
        "flowActionExecuted": False,
        "aiReviewExecuted": False,
        "reviewRecordWritten": False,
        "apiAttempts": payload.get("_restartAttempts") or [],
    }


def resolve_subtable_delete_rule_trigger_field_id(payload: Dict[str, Any]) -> str:
    trigger_field_id = first_non_empty([
        payload.get("triggerFieldId"),
        payload.get("deleteRuleTriggerFieldId"),
    ])
    if trigger_field_id:
        return trigger_field_id
    fields = get_form_config(payload)
    trigger_field_id = str(fields.get("flowDiagnostics") or "").strip()
    if not trigger_field_id:
        raise ReviewError("PARAM_MISSING", "triggerFieldId is required for subtable_delete_rule_smoke")
    return trigger_field_id


def dingtalk_yida_update_components_for_delete_rule_smoke(
    payload: Dict[str, Any],
    form_inst_id: str,
    form_uuid: str,
    trigger_field_id: str,
    trigger_value: str,
) -> Dict[str, Any]:
    app_type, user_id, system_token, access_token = dingtalk_yida_write_openapi_context(payload)
    body = {
        "noExecuteExpression": False,
        "formUuid": form_uuid,
        "updateFormDataJson": json.dumps({trigger_field_id: trigger_value}, ensure_ascii=False),
        "appType": app_type,
        "ignoreEmpty": False,
        "systemToken": system_token,
        "useLatestFormSchemaVersion": True,
        "asynchronousExecution": False,
        "formInstanceIdList": [form_inst_id],
        "userId": user_id,
    }
    return dingtalk_yida_openapi_request(
        payload,
        "PUT",
        DINGTALK_YIDA_FORM_INSTANCE_COMPONENTS_UPDATE_URL,
        body,
        "subtableDeleteRuleSmokeTrigger",
        access_token,
    )


def resolve_subtable_clear_smoke_form_instance_id(payload: Dict[str, Any]) -> str:
    form_inst_id = first_non_empty([
        payload.get("sourceFormInstId"),
        payload.get("formInstId"),
        payload.get("formInstanceId"),
        payload.get("sourceInstanceId"),
    ])
    if not form_inst_id:
        raise ReviewError("PARAM_MISSING", "sourceFormInstId/formInstId is required for subtable_clear_smoke")
    payload["sourceFormInstId"] = form_inst_id
    payload["formInstId"] = form_inst_id
    return form_inst_id


def resolve_subtable_clear_smoke_table_field_id(payload: Dict[str, Any]) -> str:
    table_field_id = first_non_empty([
        payload.get("tableFieldId"),
        payload.get("detailTableFieldId"),
        payload.get("subTableFieldId"),
    ])
    if table_field_id:
        return table_field_id
    fields = get_form_config(payload)
    table_field_id = str(fields.get("detailTable") or "").strip()
    if not table_field_id:
        raise ReviewError("PARAM_MISSING", "tableFieldId is required for subtable_clear_smoke")
    return table_field_id


def subtable_clear_smoke_strategies(before_rows: List[Any], table_field_id: str) -> List[Dict[str, Any]]:
    strategies: List[Dict[str, Any]] = [
        {
            "name": "update_subtable_empty_array",
            "actions": [{"type": "update_subtable", "rows": []}],
        },
        {
            "name": "main_put_empty_array",
            "actions": [{"type": "main_put", "rows": []}],
        },
        {
            "name": "main_put_then_update_subtable_empty_array",
            "actions": [
                {"type": "main_put", "rows": []},
                {"type": "update_subtable", "rows": []},
            ],
        },
    ]
    identity_rows = build_subtable_clear_identity_rows(before_rows, table_field_id)
    if identity_rows:
        strategies.append({
            "name": "update_subtable_identity_empty_rows",
            "actions": [{"type": "update_subtable", "rows": identity_rows}],
        })
        if any(str(row.get("rowId") or "").strip() for row in identity_rows if isinstance(row, dict)):
            strategies.append({
                "name": "update_subtable_by_row_id_empty_rows",
                "actions": [{"type": "update_subtable_by_row_id", "rows": identity_rows}],
            })
    return strategies


def build_subtable_clear_identity_rows(before_rows: List[Any], table_field_id: str) -> List[Dict[str, Any]]:
    identity_keys = {
        "id",
        "rowId",
        "row_id",
        "formInstId",
        "formInstanceId",
        "instanceId",
        "dataId",
        "data_id",
        "$id",
    }
    rows: List[Dict[str, Any]] = []
    for row in before_rows:
        if not isinstance(row, dict):
            continue
        item = {str(key): value for key, value in row.items() if str(key) in identity_keys or str(key).startswith("_") or str(key).startswith("$")}
        for key in row.keys():
            text_key = str(key)
            if text_key in item or text_key in identity_keys or text_key == table_field_id:
                continue
            if text_key.endswith("_id"):
                continue
            item[text_key] = ""
        if item:
            rows.append(item)
    return rows


def run_subtable_clear_smoke_action(
    payload: Dict[str, Any],
    form_inst_id: str,
    form_uuid: str,
    table_field_id: str,
    action: Dict[str, Any],
) -> Dict[str, Any]:
    action_type = str(action.get("type") or "")
    rows = action.get("rows")
    if not isinstance(rows, list):
        rows = []
    if action_type == "update_subtable":
        dingtalk_yida_update_subtable_for_smoke(payload, form_inst_id, table_field_id, rows, "subtableClearSmokeUpdateSubTable")
    elif action_type == "main_put":
        dingtalk_yida_put_subtable_for_smoke(payload, form_inst_id, form_uuid, table_field_id, rows, "subtableClearSmokeMainPut")
    elif action_type == "update_subtable_by_row_id":
        dingtalk_yida_update_subtable_by_row_id_for_smoke(payload, form_inst_id, form_uuid, table_field_id, rows, "subtableClearSmokeUpdateSubTableByRowId")
    else:
        raise ReviewError("BAD_SUBTABLE_CLEAR_ACTION", "Unknown subtable clear action {}".format(action_type))
    return {
        "type": action_type,
        "rowPayloadCount": len(rows),
        "rowIdentitySummary": summarize_subtable_clear_rows(rows),
    }


def dingtalk_yida_put_subtable_for_smoke(
    payload: Dict[str, Any],
    form_inst_id: str,
    form_uuid: str,
    table_field_id: str,
    rows: List[Dict[str, Any]],
    action: str,
) -> Dict[str, Any]:
    app_type, user_id, system_token, access_token = dingtalk_yida_write_openapi_context(payload)
    body = {
        "appType": app_type,
        "systemToken": system_token,
        "userId": user_id,
        "language": str(payload.get("language") or "zh_CN"),
        "formInstanceId": form_inst_id,
        "useLatestVersion": True,
        "updateFormDataJson": json.dumps({table_field_id: rows}, ensure_ascii=False),
        "useAlias": False,
        "formUuid": form_uuid,
    }
    return dingtalk_yida_openapi_request(payload, "PUT", DINGTALK_YIDA_FORM_INSTANCE_UPDATE_URL, body, action, access_token)


def dingtalk_yida_update_subtable_for_smoke(
    payload: Dict[str, Any],
    form_inst_id: str,
    table_field_id: str,
    rows: List[Dict[str, Any]],
    action: str,
) -> Dict[str, Any]:
    app_type, user_id, system_token, access_token = dingtalk_yida_write_openapi_context(payload)
    body = {
        "updateFormDataJson": json.dumps({table_field_id: rows}, ensure_ascii=False),
        "systemToken": system_token,
        "formInstanceId": form_inst_id,
        "userId": user_id,
        "appType": app_type,
        "useLatestFormSchemaVersion": True,
        "tableFieldIds": table_field_id,
        "useAlias": False,
        "language": str(payload.get("language") or "zh_CN"),
        "noExecuteExpression": False,
    }
    return dingtalk_yida_openapi_request(payload, "POST", DINGTALK_YIDA_FORM_SUBTABLE_UPDATE_URL, body, action, access_token)


def dingtalk_yida_update_subtable_by_row_id_for_smoke(
    payload: Dict[str, Any],
    form_inst_id: str,
    form_uuid: str,
    table_field_id: str,
    rows: List[Dict[str, Any]],
    action: str,
) -> Dict[str, Any]:
    app_type, user_id, system_token, access_token = dingtalk_yida_write_openapi_context(payload)
    body = {
        "appType": app_type,
        "systemToken": system_token,
        "userId": user_id,
        "formUuid": form_uuid,
        "formInstanceId": form_inst_id,
        "tableFieldId": table_field_id,
        "updateSubTableDataJson": json.dumps(rows, ensure_ascii=False),
        "useLatestFormSchemaVersion": True,
        "useAlias": False,
    }
    return dingtalk_yida_openapi_request(payload, "POST", DINGTALK_YIDA_FORM_SUBTABLE_UPDATE_BY_ROW_ID_URL, body, action, access_token)


def verify_subtable_clear_smoke_strategy(
    payload: Dict[str, Any],
    form_inst_id: str,
    table_field_id: str,
) -> Dict[str, Any]:
    retry_count = to_int(payload.get("verifyRetries"))
    if retry_count <= 0:
        retry_count = 3
    delay_seconds = float(to_int(payload.get("verifyRetryDelayMs"))) / 1000.0
    if delay_seconds <= 0:
        delay_seconds = 0.5

    attempts: List[Dict[str, Any]] = []
    row_count = 0
    for index in range(retry_count):
        rows = fetch_subtable_clear_smoke_rows(payload, form_inst_id, table_field_id)
        row_count = len(rows)
        attempts.append({
            "attempt": index + 1,
            "rowCount": row_count,
            "rowIdentitySummary": summarize_subtable_clear_rows(rows),
        })
        if row_count == 0:
            break
        if index < retry_count - 1:
            time.sleep(delay_seconds)
    return {
        "rowCount": row_count,
        "attempts": attempts,
    }


def fetch_subtable_clear_smoke_rows(payload: Dict[str, Any], form_inst_id: str, table_field_id: str) -> List[Any]:
    source_instance = fetch_dingtalk_yida_form_instance_by_id(payload, form_inst_id)
    form_data = extract_source_form_data(source_instance, {"detailTable": table_field_id})
    value = form_data.get(table_field_id)
    if isinstance(value, list):
        return value
    if not value_has_content(value):
        return []
    return [value]


def summarize_subtable_clear_rows(rows: List[Any]) -> List[Dict[str, Any]]:
    identity_keys = ("rowId", "id", "dataId", "formInstId", "formInstanceId", "instanceId", "$id")
    summary: List[Dict[str, Any]] = []
    for row in rows[:5]:
        if not isinstance(row, dict):
            summary.append({"type": row.__class__.__name__})
            continue
        present_identity_keys = [key for key in identity_keys if value_has_content(row.get(key))]
        visible_field_count = len([
            key for key, value in row.items()
            if key not in identity_keys and not str(key).startswith("_") and value_has_content(value)
        ])
        summary.append({
            "identityKeys": present_identity_keys,
            "fieldCount": len(row),
            "visibleFieldCount": visible_field_count,
        })
    return summary


def resolve_source_form_instance_id_for_writeback(payload: Dict[str, Any]) -> str:
    process_instance_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
    form_inst_id = trusted_source_form_instance_id(payload)
    if form_inst_id:
        return form_inst_id

    bad_source_key, bad_source = source_form_instance_id_equaling_process_id(payload)
    if bad_source:
        raise_invalid_source_form_instance_id(payload, bad_source_key, bad_source)

    if not bad_source and (formal_payload_has_strong_identity(payload) or (
        env_bool("YIDA_ALLOW_DOCUMENT_NO_ONLY_LOOKUP", False) and formal_payload_has_lookup_identity(payload)
    )):
        try:
            resolve_official_process_context(payload, False)
        except Exception as exc:
            payload.setdefault("_warnings", []).append(
                "source form instance lookup failed: {}".format(safe_error(exc, 500))
            )
        form_inst_id = trusted_source_form_instance_id(payload)
        if form_inst_id:
            return form_inst_id
    if process_instance_id:
        return resolve_source_form_instance_id_from_process_context(payload, process_instance_id, bad_source)
    raise ReviewError("PARAM_MISSING", "sourceFormInstId is required for official form writeback")


def resolve_source_form_instance_id_from_process_context(
    payload: Dict[str, Any],
    process_instance_id: str,
    previous_source_form_inst_id: str = "",
) -> str:
    process_instance_id = str(process_instance_id or "").strip()
    if not process_instance_id:
        raise ReviewError("PARAM_MISSING", "processInstanceId is required for source form instance lookup")
    source_instance = fetch_dingtalk_yida_process_instance(payload, process_instance_id)
    payload["_sourceInstance"] = source_instance
    validate_process_context_for_source_writeback(payload, source_instance, process_instance_id)
    form_inst_id = find_first_value(source_instance, ["formInstId", "formInstanceId", "instanceId"])
    if not form_inst_id:
        append_restart_attempt(payload, {
            "stage": "sourceFormInstIdResolve",
            "result": "missing",
            "processInstanceId": mask_identifier(process_instance_id),
            "previousSourceFormInstId": mask_identifier(previous_source_form_inst_id),
        })
        raise ReviewError(
            "SOURCE_FORM_INSTANCE_NOT_FOUND",
            "processInstanceInfo did not return formInstanceId for source form writeback",
        )
    payload["sourceFormInstId"] = form_inst_id
    payload["formInstId"] = form_inst_id
    payload["sourceFormInstIdSource"] = "processInstanceInfo.formInstId"
    append_restart_attempt(payload, {
        "stage": "sourceFormInstIdResolve",
        "result": "success",
        "source": "processInstanceInfo.formInstId",
        "processInstanceId": mask_identifier(process_instance_id),
        "previousSourceFormInstId": mask_identifier(previous_source_form_inst_id),
        "sourceFormInstId": mask_identifier(form_inst_id),
    })
    return form_inst_id


def validate_process_context_for_source_writeback(
    payload: Dict[str, Any],
    data: Any,
    process_instance_id: str,
) -> None:
    source_form_uuid = str(payload.get("sourceFormUuid") or payload.get("formUuid") or "").strip()
    expected_document_no = str(payload.get("documentNo") or "").strip()
    source_fields = FORM_SOURCE_FIELDS.get(source_form_uuid, {})
    form_data = extract_source_form_data(data, source_fields)
    actual_process_id = find_first_value(data, ["processInstanceId", "procInsId", "procInstId", "processInstId"])
    actual_form_uuid = find_first_value(data, ["sourceFormUuid", "formUuid", "formId", "__masterdata_form_uuid"])
    expected_document_no_source = document_no_log_source(payload)
    actual_document_no = ""
    document_no_field = source_fields.get("documentNo", "")
    if document_no_field and isinstance(form_data, dict):
        actual_document_no = simple_text_value(form_data.get(document_no_field))
    if not actual_document_no:
        actual_document_no = find_first_value(data, ["documentNo", "docNo", "serialNo", "serialNumber"])

    mismatches: List[str] = []
    if actual_process_id and process_instance_id and actual_process_id != process_instance_id:
        mismatches.append("processInstanceId expected {} but was {}".format(
            mask_identifier(process_instance_id),
            mask_identifier(actual_process_id),
        ))
    if source_form_uuid and actual_form_uuid and actual_form_uuid != source_form_uuid:
        mismatches.append("formUuid expected {} but was {}".format(source_form_uuid, actual_form_uuid))
    if expected_document_no and actual_document_no and expected_document_no != actual_document_no:
        override_detail = {
            "stage": "sourceFormInstIdResolve",
            "result": "documentNoOverride",
            "processInstanceId": mask_identifier(process_instance_id),
            "expected": {
                "formUuid": source_form_uuid,
                "documentNo": mask_identifier(expected_document_no),
                "documentNoSource": expected_document_no_source,
            },
            "actual": {
                "processInstanceId": mask_identifier(actual_process_id),
                "formInstanceId": mask_identifier(find_first_value(data, ["formInstId", "formInstanceId", "instanceId"])),
                "formUuid": actual_form_uuid,
                "documentNo": mask_identifier(actual_document_no),
                "documentNoSource": "processInstanceInfo.formData",
            },
            "mismatchReason": "documentNo expected {} but was {}".format(
                mask_identifier(expected_document_no),
                mask_identifier(actual_document_no),
            ),
        }
        append_restart_attempt(payload, override_detail)
        payload.setdefault("_warnings", []).append(
            "documentNo overridden from processInstanceInfo: expected {} from {}, actual {}".format(
                mask_identifier(expected_document_no),
                expected_document_no_source or "unknown",
                mask_identifier(actual_document_no),
            )
        )
        payload["_previousDocumentNo"] = expected_document_no
        payload["_previousDocumentNoSource"] = expected_document_no_source
        payload["documentNo"] = actual_document_no
        payload["documentNoSource"] = "processInstanceInfo.formData"
    if not mismatches:
        return

    detail = {
        "stage": "sourceFormInstIdResolve",
        "result": "mismatch",
        "processInstanceId": mask_identifier(process_instance_id),
        "expected": {
            "formUuid": source_form_uuid,
            "documentNo": mask_identifier(expected_document_no),
            "documentNoSource": expected_document_no_source,
        },
        "actual": {
            "processInstanceId": mask_identifier(actual_process_id),
            "formInstanceId": mask_identifier(find_first_value(data, ["formInstId", "formInstanceId", "instanceId"])),
            "formUuid": actual_form_uuid,
            "documentNo": mask_identifier(actual_document_no),
            "documentNoSource": "processInstanceInfo.formData" if actual_document_no else "",
        },
        "mismatchReason": "; ".join(mismatches),
    }
    append_restart_attempt(payload, detail)
    error = ReviewError(
        "SOURCE_FORM_CONTEXT_MISMATCH",
        "process context mismatch for source form writeback: " + "; ".join(mismatches),
    )
    setattr(error, "detail", detail)
    raise error


def dingtalk_yida_openapi_context(payload: Dict[str, Any]) -> Tuple[str, str, str, str]:
    app_type = str(payload.get("appType") or APP_TYPE_DEFAULT).strip()
    user_id = first_non_empty([
        payload.get("userId"),
        payload.get("operateUserId"),
        payload.get("triggerUserId"),
        env_value("YIDA_USER_ID", ""),
    ])
    system_token = env_value("YIDA_SYSTEM_TOKEN", "")
    if not app_type:
        raise ReviewError("PARAM_MISSING", "appType is required")
    if not user_id:
        raise ReviewError("PARAM_MISSING", "YIDA_USER_ID or triggerUserId is required")
    if not system_token:
        raise ReviewError("ENV_MISSING", "YIDA_SYSTEM_TOKEN is not configured")
    return app_type, user_id, system_token, get_dingtalk_access_token()


def dingtalk_yida_write_openapi_context(payload: Dict[str, Any]) -> Tuple[str, str, str, str]:
    write_user_id = first_non_empty([
        payload.get("writeUserId"),
        env_value("YIDA_WRITE_USER_ID", ""),
    ])
    if not write_user_id:
        return dingtalk_yida_openapi_context(payload)

    app_type = str(payload.get("appType") or APP_TYPE_DEFAULT).strip()
    system_token = env_value("YIDA_SYSTEM_TOKEN", "")
    if not app_type:
        raise ReviewError("PARAM_MISSING", "appType is required")
    if not system_token:
        raise ReviewError("ENV_MISSING", "YIDA_SYSTEM_TOKEN is not configured")
    return app_type, write_user_id, system_token, get_dingtalk_access_token()


def dingtalk_yida_openapi_request(
    payload: Dict[str, Any],
    method: str,
    url: str,
    body: Dict[str, Any],
    action: str,
    access_token: Optional[str] = None,
) -> Dict[str, Any]:
    access_token = access_token or get_dingtalk_access_token()
    headers = {
        "Content-Type": "application/json",
        "x-acs-dingtalk-access-token": access_token,
    }
    append_restart_attempt(payload, {
        "stage": action,
        "method": method,
        "url": url,
        "requestShape": sorted(body.keys()),
    })
    try:
        resp = http_request(method, url, headers=headers, json_body=body, timeout_seconds=HTTP_TIMEOUT_SECONDS)
    except Exception as exc:
        error = safe_error(exc, 500)
        append_restart_attempt(payload, {
            "stage": action,
            "result": "http_exception",
            "error": error,
        })
        raise ReviewError("DINGTALK_YIDA_OPENAPI_HTTP_ERROR", "{} request failed: {}".format(action, error)) from exc
    if resp.status_code >= 400:
        append_restart_attempt(payload, {
            "stage": action,
            "statusCode": resp.status_code,
            "contentType": response_content_type(resp),
            "responsePreview": response_body_preview(resp),
        })
        raise ReviewError(
            "DINGTALK_YIDA_OPENAPI_HTTP_ERROR",
            "{} {} HTTP {}{}".format(action, method.upper(), resp.status_code, response_body_suffix(resp)),
        )
    try:
        data = resp.json()
    except json.JSONDecodeError as exc:
        append_restart_attempt(payload, {
            "stage": action,
            "statusCode": resp.status_code,
            "contentType": response_content_type(resp),
            "result": "non_json",
        })
        raise ReviewError(
            "DINGTALK_YIDA_OPENAPI_BAD_RESPONSE",
            "{} returned non-JSON response{}".format(action, response_content_type_suffix(resp)),
        ) from exc
    try:
        ensure_dingtalk_openapi_success(data, action)
    except ReviewError as exc:
        append_restart_attempt(payload, {
            "stage": action,
            "statusCode": resp.status_code,
            "result": "api_error",
            "error": safe_error(exc, 500),
        })
        raise
    append_restart_attempt(payload, {
        "stage": action,
        "statusCode": resp.status_code,
        "result": "success",
    })
    return data


def complete_flow_task(payload: Dict[str, Any], route_decision: str, remark: str) -> str:
    if not env_bool("YIDA_WRITE_ENABLED", True):
        return ""

    should_return = route_decision == "return_to_drafter"
    todo_context = resolve_current_todo_context(payload, should_return)
    if should_return:
        return return_flow_task(payload, remark, todo_context)
    return execute_pass_flow_task(payload, route_decision, remark, todo_context)


def resolve_current_todo_context(payload: Dict[str, Any], validate_process_context: bool = False) -> Dict[str, str]:
    append_flow_id_diagnostics(payload, "before")
    process_instance_id, process_source = selected_flow_process_instance_id(payload)
    if not process_instance_id:
        process_instance_id, process_source = explicit_flow_action_process_instance_id(payload)
    if not process_instance_id:
        try:
            resolve_official_process_context(payload, True)
        except Exception as exc:
            payload.setdefault("_warnings", []).append(
                "process context fallback failed before operationRecords: {}".format(safe_error(exc, 500))
            )
        process_instance_id, process_source = selected_flow_process_instance_id(payload)
        if not process_instance_id:
            process_instance_id, process_source = explicit_flow_action_process_instance_id(payload)
    if not process_instance_id:
        append_restart_attempt(payload, {
            "stage": "currentTodoContextFailed",
            "reason": "processInstanceId missing",
            "processInstanceIdSource": process_source,
        })
        append_flow_id_diagnostics(payload, "after")
        return {}

    payload["processInstanceId"] = process_instance_id
    try:
        app_type, query_user_id, system_token, access_token = dingtalk_yida_openapi_context(payload)
    except Exception as exc:
        append_restart_attempt(payload, {
            "stage": "currentTodoContextFailed",
            "reason": "openapi context missing",
            "error": safe_error(exc, 500),
            "processInstanceId": mask_identifier(process_instance_id),
        })
        append_flow_id_diagnostics(payload, "after")
        return {}

    if validate_process_context:
        try:
            validate_and_apply_process_context(
                payload,
                process_instance_id,
                query_user_id,
                system_token,
                access_token,
                True,
            )
            process_instance_id = str(payload.get("processInstanceId") or process_instance_id)
        except Exception as exc:
            payload.setdefault("_warnings", []).append(
                "process context diagnostic skipped before operationRecords: {}".format(safe_error(exc, 500))
            )
    try:
        data = fetch_dingtalk_yida_operation_records(
            payload,
            process_instance_id,
            query_user_id,
            system_token,
            access_token,
        )
    except Exception as exc:
        append_restart_attempt(payload, {
            "stage": "currentTodoContextFailed",
            "reason": "operationRecords failed",
            "error": safe_error(exc, 500),
            "processInstanceId": mask_identifier(process_instance_id),
        })
        append_flow_id_diagnostics(payload, "after")
        return {}

    context = resolve_current_todo_context_from_operation_records(
        payload,
        normalize_rows(data),
        require_target_activity=True,
        failure_stage="currentTodoContextFailed",
    )
    apply_current_todo_context(payload, context)
    append_flow_id_diagnostics(payload, "after")
    return context


def explicit_flow_action_process_instance_id(payload: Dict[str, Any]) -> Tuple[str, str]:
    process_instance_id = first_non_empty([
        payload.get("processInstanceId"),
        payload.get("procInsId"),
        payload.get("procInstanceId"),
        payload.get("procInstId"),
    ])
    if not process_instance_id:
        return "", "missing"
    return process_instance_id, explicit_process_instance_id_source(payload, process_instance_id)


def apply_current_todo_context(payload: Dict[str, Any], context: Dict[str, str]) -> None:
    if not context:
        return
    payload["processInstanceId"] = context.get("processInstanceId") or payload.get("processInstanceId")
    payload["taskId"] = context.get("taskId") or payload.get("taskId")
    payload["currentActivityId"] = context.get("currentActivityId") or payload.get("currentActivityId")
    payload["flowTaskUserId"] = context.get("userId") or payload.get("flowTaskUserId")
    if context.get("targetActivityId"):
        payload["targetActivityId"] = context["targetActivityId"]
    append_restart_attempt(payload, {
        "stage": "currentTodoContextSelected",
        "processInstanceId": mask_identifier(str(context.get("processInstanceId") or "")),
        "taskId": mask_identifier(str(context.get("taskId") or "")),
        "activityId": str(context.get("currentActivityId") or ""),
        "targetActivityId": str(context.get("targetActivityId") or ""),
        "operatorUserId": mask_identifier(str(context.get("operatorUserId") or "")),
        "taskUserId": mask_identifier(str(context.get("taskUserId") or "")),
        "userId": mask_identifier(str(context.get("userId") or "")),
        "operatorName": str(context.get("operatorName") or ""),
    })


def execute_pass_flow_task(
    payload: Dict[str, Any],
    route_decision: str,
    remark: str,
    todo_context: Optional[Dict[str, str]] = None,
) -> str:
    if todo_context:
        apply_current_todo_context(payload, todo_context)

    forward_route = "manual_review" if route_decision == "manual_review" else "pass_to_review"
    task_id = str(payload.get("taskId") or "").strip()
    process_instance_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
    user_id = resolve_flow_action_user_id(payload)
    if not task_id or not process_instance_id:
        return "taskId/processInstanceId missing; flow task was not auto-completed"
    if not user_id:
        return "flow task approver userId missing; flow task was not auto-completed"

    app_type, user_id, system_token, access_token = dingtalk_yida_flow_action_context(payload)
    body = {
        "appType": app_type,
        "systemToken": system_token,
        "userId": user_id,
        "processInstanceId": process_instance_id,
        "taskId": normalize_task_id_for_openapi(task_id),
        "outResult": "AGREE",
        "remark": remark + "，routeDecision={}".format(forward_route),
        "language": str(payload.get("language") or "zh_CN"),
        "noExecuteExpressions": "n",
    }
    data = dingtalk_yida_openapi_request(payload, "POST", DINGTALK_YIDA_TASK_EXECUTE_URL, body, "executeTask", access_token)
    append_restart_attempt(payload, {
        "stage": "executeTask.latest",
        "result": "success",
        "routeDecision": forward_route,
        "processInstanceId": mask_identifier(process_instance_id),
        "taskId": mask_identifier(task_id),
        "activityId": str(payload.get("currentActivityId") or ""),
        "userId": mask_identifier(user_id),
        "responsePreview": safe_log_value(data),
    })
    verification = verify_execute_task_effect(
        payload,
        task_id,
        process_instance_id,
        str(payload.get("currentActivityId") or ""),
        user_id,
        system_token,
        access_token,
    )
    if verification == "changed":
        return ""
    if verification.startswith("incomplete:"):
        return "executeTask completed; verification incomplete: " + verification[len("incomplete:"):].strip()
    return "executeTask completed but flow task did not change"


def ensure_flow_runtime_context(payload: Dict[str, Any], require_activity: bool) -> None:
    if flow_context_ready_for_action(payload, require_activity):
        return
    attempts = flow_context_wait_attempts(payload)
    delay_seconds = flow_context_wait_delay_seconds(payload)
    for attempt in range(attempts):
        try:
            resolve_official_process_context(payload, require_activity)
        except Exception as exc:
            payload.setdefault("_warnings", []).append(
                "flow runtime context hydration failed: {}".format(safe_error(exc, 500))
            )
        if flow_context_ready_for_action(payload, require_activity):
            return
        if attempt < attempts - 1:
            append_restart_attempt(payload, {
                "stage": "flowContextWait",
                "attempt": attempt + 1,
                "delaySeconds": delay_seconds,
                "reason": "submit_success task context not ready" if is_submit_success_trigger(payload) else "task context not ready",
            })
            if delay_seconds > 0:
                time.sleep(delay_seconds)


def flow_context_ready_for_action(payload: Dict[str, Any], require_activity: bool) -> bool:
    return flow_runtime_context_ready(payload, require_activity) and flow_task_user_ready(payload)


def flow_context_wait_attempts(payload: Dict[str, Any]) -> int:
    explicit = to_int(payload.get("flowContextWaitAttempts") or payload.get("taskContextWaitAttempts"))
    if explicit > 0:
        return explicit
    if is_submit_success_trigger(payload):
        configured = to_int(env_value("YIDA_SUBMIT_SUCCESS_CONTEXT_WAIT_ATTEMPTS", "6"))
        return configured if configured > 0 else 6
    return 1


def flow_context_wait_delay_seconds(payload: Dict[str, Any]) -> float:
    explicit = first_non_empty([
        payload.get("flowContextWaitDelaySeconds"),
        payload.get("taskContextWaitDelaySeconds"),
    ])
    if explicit:
        try:
            return max(0.0, float(explicit))
        except (TypeError, ValueError):
            return 0.0
    if is_submit_success_trigger(payload):
        try:
            return max(0.0, float(env_value("YIDA_SUBMIT_SUCCESS_CONTEXT_WAIT_DELAY_SECONDS", "2")))
        except (TypeError, ValueError):
            return 2.0
    return 0.0


def resolve_official_process_context(payload: Dict[str, Any], require_activity: bool) -> None:
    if flow_context_ready_for_action(payload, require_activity):
        return

    app_type, user_id, system_token, access_token = dingtalk_yida_openapi_context(payload)
    candidate_ids = process_instance_id_candidates_from_payload(payload)
    for process_instance_id in candidate_ids:
        if validate_and_apply_process_context(
            payload,
            process_instance_id,
            user_id,
            system_token,
            access_token,
            require_activity,
        ):
            return

    if has_authoritative_flow_process_id(payload):
        return

    for process_instance_id in query_official_process_instance_candidates(
        payload,
        app_type,
        user_id,
        system_token,
        access_token,
    ):
        if validate_and_apply_process_context(
            payload,
            process_instance_id,
            user_id,
            system_token,
            access_token,
            require_activity,
        ):
            return


def process_instance_id_candidates_from_payload(payload: Dict[str, Any]) -> List[str]:
    candidates: List[str] = []
    source_ids = set(unique_strings([
        payload.get("sourceFormInstId"),
        payload.get("formInstId"),
        payload.get("sourceInstanceId"),
        payload.get("formInstanceId"),
    ]))
    detail_url_process_id = process_id_from_detail_url(payload)
    if detail_url_process_id:
        return [detail_url_process_id]
    request_id_source_process_id = process_id_from_request_id_source_alias(payload)
    if request_id_source_process_id:
        return [request_id_source_process_id]
    existing = first_non_empty([
        payload.get("processInstanceId"),
        payload.get("procInsId"),
        payload.get("procInstanceId"),
        payload.get("procInstId"),
    ])
    if existing and existing not in source_ids:
        candidates.append(existing)
    elif existing and existing in source_ids:
        append_restart_attempt(payload, {
            "stage": "processContext",
            "result": "skipped",
            "reason": "processInstanceId equals sourceFormInstId",
            "processInstanceId": mask_identifier(existing),
        })
    return unique_strings(candidates)


def selected_flow_process_instance_id(payload: Dict[str, Any]) -> Tuple[str, str]:
    source_ids = set(unique_strings([
        payload.get("sourceFormInstId"),
        payload.get("formInstId"),
        payload.get("sourceInstanceId"),
        payload.get("formInstanceId"),
    ]))
    detail_url_process_id = process_id_from_detail_url(payload)
    if detail_url_process_id:
        return detail_url_process_id, "url.procInsId"
    request_id_source_process_id = process_id_from_request_id_source_alias(payload)
    if request_id_source_process_id:
        return request_id_source_process_id, "sourceFormInstId_equals_requestIdUuid"
    existing = first_non_empty([
        payload.get("processInstanceId"),
        payload.get("procInsId"),
        payload.get("procInstanceId"),
        payload.get("procInstId"),
    ])
    if existing and existing not in source_ids:
        declared_source = str(payload.get("processInstanceIdSource") or "").strip()
        return existing, declared_source or explicit_process_instance_id_source(payload, existing)
    return "", "missing"


def has_authoritative_flow_process_id(payload: Dict[str, Any]) -> bool:
    _, source = selected_flow_process_instance_id(payload)
    return source in ("url.procInsId", "sourceFormInstId_equals_requestIdUuid")


def explicit_process_instance_id_source(payload: Dict[str, Any], process_instance_id: str) -> str:
    process_id = str(process_instance_id or "").strip()
    if not process_id:
        return "missing"
    for key in ("processInstanceId", "procInsId", "procInstanceId", "procInstId"):
        if str(payload.get(key) or "").strip() == process_id:
            return "payload.{}".format(key)
    return "payload.processInstanceId"


def process_id_from_request_id_source_alias(payload: Dict[str, Any]) -> str:
    source_inst_id = first_non_empty([
        payload.get("sourceFormInstId"),
        payload.get("formInstId"),
        payload.get("sourceInstanceId"),
        payload.get("formInstanceId"),
    ])
    if not source_inst_id:
        return ""
    request_process_id = process_id_from_request_id(payload)
    if request_process_id != source_inst_id:
        return ""
    return request_process_id


def process_id_from_request_id(payload: Dict[str, Any]) -> str:
    request_id = str(payload.get("requestId") or "").strip()
    if not request_id:
        return ""
    match = re.match(r"^formal-({})-\d+$".format(UUID_PATTERN), request_id)
    return match.group(1) if match else ""


def process_id_from_detail_url(payload: Dict[str, Any]) -> str:
    detail_url = first_non_empty([
        payload.get("processDetailUrl"),
        payload.get("detailUrl"),
        payload.get("formDetailUrl"),
        payload.get("url"),
    ])
    if not detail_url:
        return ""
    parsed = urlparse(detail_url)
    query = parse_qs(parsed.query)
    return first_non_empty([
        first_query_value(query, "procInsId"),
        first_query_value(query, "processInstanceId"),
        first_query_value(query, "procInstId"),
    ])


def validate_and_apply_process_context(
    payload: Dict[str, Any],
    process_instance_id: str,
    user_id: str,
    system_token: str,
    access_token: str,
    require_activity: bool,
) -> bool:
    process_instance_id = str(process_instance_id or "").strip()
    if not process_instance_id:
        return False
    try:
        data = fetch_dingtalk_yida_process_instance(payload, process_instance_id)
    except Exception as exc:
        append_restart_attempt(payload, {
            "stage": "processContext",
            "processInstanceId": mask_identifier(process_instance_id),
            "result": "invalid",
            "error": safe_error(exc, 500),
        })
        return False

    allow_authoritative_mismatch = False
    match_diagnostics = process_instance_match_diagnostics(payload, data, process_instance_id)
    if not match_diagnostics.get("matches"):
        allow_mismatch = authoritative_process_context_mismatch_can_continue(payload, process_instance_id)
        allow_authoritative_mismatch = allow_mismatch
        append_restart_attempt(payload, {
            "stage": "processContext",
            "processInstanceId": mask_identifier(process_instance_id),
            "result": "mismatch",
            "mismatchReason": match_diagnostics.get("mismatchReason") or "unknown mismatch",
            "expected": match_diagnostics.get("expected") or {},
            "actual": match_diagnostics.get("actual") or {},
            "continued": allow_mismatch,
            "selectedProcessInstanceIdSource": match_diagnostics.get("selectedProcessInstanceIdSource") or "",
        })
        if not allow_mismatch:
            return False
        payload.setdefault("_warnings", []).append(
            "processContext mismatch allowed for authoritative process id: {}".format(
                match_diagnostics.get("mismatchReason") or "unknown mismatch"
            )
        )

    evidence_source = process_id_evidence_source(payload, process_instance_id)
    real_process_id = find_first_value(data, ["processInstanceId", "procInsId", "procInstId", "processInstId"])
    payload["processInstanceId"] = process_instance_id if allow_authoritative_mismatch else (real_process_id or process_instance_id)
    if evidence_source:
        payload["processInstanceIdSource"] = evidence_source
    payload["_sourceInstance"] = data
    append_restart_attempt(payload, {
        "stage": "processContextAccepted",
        "processInstanceId": mask_identifier(payload.get("processInstanceId") or ""),
        "sourceFormInstId": mask_identifier(payload.get("sourceFormInstId") or payload.get("formInstId") or ""),
        "actualFormInstId": mask_identifier(find_first_value(data, [
            "formInstId",
            "formInstanceId",
            "instanceId",
            "sourceFormInstId",
            "__masterdata_form_inst_id",
        ])),
    })
    apply_process_runtime_context(payload, data)
    apply_source_instance_id_from_process(payload, data)

    hydrate_task_context_from_operation_records(
        payload,
        str(payload.get("processInstanceId") or process_instance_id),
        user_id,
        system_token,
        access_token,
    )
    ready = flow_context_ready_for_action(payload, require_activity)
    if require_activity and not ready:
        clear_flow_runtime_context(payload)
        append_restart_attempt(payload, {
            "stage": "processContextRejected",
            "reason": "current task not resolved from operationRecords",
            "processInstanceId": mask_identifier(str(payload.get("processInstanceId") or process_instance_id)),
        })
    return ready


def apply_source_instance_id_from_process(payload: Dict[str, Any], data: Any) -> None:
    existing_source_inst_id = str(payload.get("sourceFormInstId") or payload.get("formInstId") or "").strip()
    process_instance_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
    if existing_source_inst_id and existing_source_inst_id != process_instance_id:
        return
    form_inst_id = find_first_value(data, ["formInstId", "formInstanceId", "instanceId"])
    if form_inst_id:
        payload["sourceFormInstId"] = form_inst_id
        payload["formInstId"] = form_inst_id


def process_instance_matches_payload(payload: Dict[str, Any], data: Any, process_instance_id: str = "") -> bool:
    return bool(process_instance_match_diagnostics(payload, data, process_instance_id).get("matches"))


def process_instance_match_diagnostics(payload: Dict[str, Any], data: Any, process_instance_id: str = "") -> Dict[str, Any]:
    source_inst_id = str(payload.get("sourceFormInstId") or payload.get("formInstId") or "").strip()
    source_form_uuid = str(payload.get("sourceFormUuid") or payload.get("formUuid") or "").strip()
    document_no = str(payload.get("documentNo") or "").strip()
    matched = False
    has_identity_criteria = bool(source_inst_id or document_no)
    mismatch_reasons: List[str] = []
    source_fields = FORM_SOURCE_FIELDS.get(source_form_uuid, {})
    form_data = extract_source_form_data(data, source_fields)
    actual_process_id = find_first_value(data, ["processInstanceId", "procInsId", "procInstId", "processInstId"])
    actual_inst_id = find_first_value(data, ["formInstId", "formInstanceId", "instanceId", "sourceFormInstId"])
    actual_form_uuid = find_first_value(data, ["sourceFormUuid", "formUuid", "formId", "__masterdata_form_uuid"])
    actual_doc_no = ""
    doc_field = source_fields.get("documentNo", "")
    if doc_field and isinstance(form_data, dict):
        actual_doc_no = simple_text_value(form_data.get(doc_field))
    if not actual_doc_no:
        actual_doc_no = find_first_value(data, ["documentNo", "docNo", "serialNo", "serialNumber"])
    selected_process_id, selected_process_source = selected_flow_process_instance_id(payload)

    if actual_process_id and process_instance_id and actual_process_id != process_instance_id:
        mismatch_reasons.append("processInstanceId mismatch")

    ignore_source_inst_id = source_form_inst_id_matches_process_id_evidence(payload, process_instance_id)
    if source_inst_id and not ignore_source_inst_id:
        if actual_inst_id:
            if actual_inst_id != source_inst_id:
                mismatch_reasons.append("sourceFormInstId mismatch")
            matched = True

    if source_form_uuid:
        if actual_form_uuid:
            if actual_form_uuid != source_form_uuid:
                mismatch_reasons.append("formUuid mismatch")
            matched = True

    if document_no:
        if actual_doc_no:
            if actual_doc_no != document_no:
                mismatch_reasons.append("documentNo mismatch")
            matched = True

    matches = not mismatch_reasons and (matched if has_identity_criteria else True)
    if not matches and not mismatch_reasons:
        mismatch_reasons.append("identity criteria not matched in processInstanceInfo")

    return {
        "matches": matches,
        "mismatchReason": "; ".join(mismatch_reasons),
        "expected": {
            "processInstanceId": mask_identifier(str(process_instance_id or selected_process_id or "")),
            "selectedProcessInstanceIdForFlow": mask_identifier(selected_process_id),
            "selectedProcessInstanceIdSource": selected_process_source,
            "sourceFormInstId": mask_identifier(source_inst_id),
            "formUuid": source_form_uuid,
            "documentNo": mask_identifier(document_no),
        },
        "actual": {
            "processInstanceId": mask_identifier(actual_process_id),
            "formInstanceId": mask_identifier(actual_inst_id),
            "formUuid": actual_form_uuid,
            "documentNo": mask_identifier(actual_doc_no),
            "status": short_diagnostic_text(find_first_value(data, ["status", "processStatus", "instanceStatus", "result"])),
            "originatorUserId": mask_identifier(find_first_value(data, ["originatorUserId", "creatorUserId", "userId", "submitUserId"])),
            "title": short_diagnostic_text(find_first_value(data, ["title", "name", "processTitle", "instanceTitle"])),
        },
        "selectedProcessInstanceIdSource": selected_process_source,
    }


def short_diagnostic_text(value: Any, max_length: int = 120) -> str:
    text = simple_text_value(value)
    if len(text) <= max_length:
        return text
    return text[:max_length] + "..."


def authoritative_process_context_mismatch_can_continue(payload: Dict[str, Any], process_instance_id: str) -> bool:
    selected_process_id, selected_process_source = selected_flow_process_instance_id(payload)
    return (
        bool(selected_process_id)
        and selected_process_id == str(process_instance_id or "").strip()
        and selected_process_source in ("url.procInsId", "sourceFormInstId_equals_requestIdUuid")
    )


def source_form_inst_id_matches_process_id_evidence(payload: Dict[str, Any], process_instance_id: str) -> bool:
    process_id = str(process_instance_id or "").strip()
    if not process_id:
        return False
    source_inst_id = first_non_empty([
        payload.get("sourceFormInstId"),
        payload.get("formInstId"),
        payload.get("sourceInstanceId"),
        payload.get("formInstanceId"),
    ])
    if source_inst_id != process_id:
        return False
    return bool(process_id_evidence_source(payload, process_id))


def process_id_evidence_source(payload: Dict[str, Any], process_instance_id: str) -> str:
    process_id = str(process_instance_id or "").strip()
    if not process_id:
        return ""
    if process_id_from_detail_url(payload) == process_id:
        return "url.procInsId"
    if process_id_from_request_id_source_alias(payload) == process_id:
        return "sourceFormInstId_equals_requestIdUuid"
    return ""


def hydrate_task_context_from_operation_records(
    payload: Dict[str, Any],
    process_instance_id: str,
    user_id: str,
    system_token: str,
    access_token: str,
) -> None:
    if not process_instance_id:
        return
    try:
        data = fetch_dingtalk_yida_operation_records(payload, process_instance_id, user_id, system_token, access_token)
    except Exception as exc:
        payload.setdefault("_warnings", []).append(
            "operationRecords context hydration failed: {}".format(safe_error(exc, 500))
        )
        return
    task_context = resolve_restart_context_from_operation_records(payload, normalize_rows(data))
    if task_context.get("taskId") or task_context.get("currentActivityId") or task_context.get("userId"):
        append_restart_attempt(payload, {
            "stage": "taskContextSelected",
            "source": "operationRecords",
            "taskId": mask_identifier(task_context.get("taskId") or ""),
            "activityId": task_context.get("currentActivityId") or "",
            "targetActivityId": task_context.get("targetActivityId") or "",
            "userId": mask_identifier(task_context.get("userId") or ""),
        })
    if task_context.get("taskId") and not str(payload.get("taskId") or "").strip():
        payload["taskId"] = task_context["taskId"]
    if task_context.get("currentActivityId") and (
        not str(payload.get("currentActivityId") or payload.get("activityId") or payload.get("currentNodeId") or "").strip()
        or is_start_activity_id(payload.get("currentActivityId") or payload.get("activityId") or payload.get("currentNodeId"))
    ):
        payload["currentActivityId"] = task_context["currentActivityId"]
    if task_context.get("userId") and not str(payload.get("flowTaskUserId") or payload.get("currentApproverUserId") or "").strip():
        payload["flowTaskUserId"] = task_context["userId"]
    if task_context.get("targetActivityId") and not str(payload.get("targetActivityId") or "").strip():
        payload["targetActivityId"] = task_context["targetActivityId"]
    if not str(payload.get("taskId") or "").strip() or not str(
        payload.get("currentActivityId")
        or payload.get("activityId")
        or payload.get("currentNodeId")
        or ""
    ).strip():
        apply_process_runtime_context(payload, data)


def extract_current_task_context_from_operation_records(data: Any) -> Dict[str, str]:
    current_records = [
        record
        for record in normalize_rows(data)
        if isinstance(record, dict) and is_current_operation_task_record(record)
    ]
    selected = select_unique_current_operation_record({}, current_records) if current_records else {}
    if not selected:
        return {"taskId": "", "activityId": "", "userId": ""}
    return {
        "taskId": operation_record_task_id(selected),
        "activityId": operation_record_activity_id(selected),
        "userId": extract_operation_record_task_user_id(selected),
    }


def summarize_operation_records(records: List[Any], limit: int = 20) -> List[Dict[str, Any]]:
    summaries: List[Dict[str, Any]] = []
    for record in records[:limit]:
        if not isinstance(record, dict):
            continue
        summaries.append({
            "type": str(record.get("type") or ""),
            "taskType": str(record.get("taskType") or ""),
            "action": str(record.get("action") or ""),
            "actionExt": str(record.get("actionExt") or ""),
            "actionExit": str(record.get("actionExit") or ""),
            "status": str(record.get("status") or ""),
            "taskStatus": str(record.get("taskStatus") or ""),
            "activityStatus": str(record.get("activityStatus") or ""),
            "processInstanceId": mask_identifier(operation_record_process_instance_id(record)),
            "taskId": mask_identifier(operation_record_task_id(record)),
            "activityId": operation_record_activity_id(record),
            "operatorName": str(record.get("operatorName") or ""),
            "taskUserId": mask_identifier(extract_operation_record_direct_task_user_id(record)),
            "operatorUserId": mask_identifier(str(record.get("operatorUserId") or "")),
            "isCurrentTask": is_current_operation_task_record(record),
        })
    return summaries


def mask_restart_context(context: Dict[str, str]) -> Dict[str, str]:
    if not context:
        return {}
    return {
        "processInstanceId": mask_identifier(str(context.get("processInstanceId") or "")),
        "taskId": mask_identifier(str(context.get("taskId") or "")),
        "currentActivityId": str(context.get("currentActivityId") or ""),
        "targetActivityId": str(context.get("targetActivityId") or ""),
        "userId": mask_identifier(str(context.get("userId") or "")),
        "operatorUserId": mask_identifier(str(context.get("operatorUserId") or "")),
        "operatorName": str(context.get("operatorName") or ""),
    }


def resolve_restart_context_from_operation_records(payload: Dict[str, Any], records: List[Any]) -> Dict[str, str]:
    return resolve_current_todo_context_from_operation_records(
        payload,
        records,
        require_target_activity=True,
        failure_stage="restartContextFailed",
    )


def resolve_current_todo_context_from_operation_records(
    payload: Dict[str, Any],
    records: List[Any],
    require_target_activity: bool = False,
    failure_stage: str = "currentTodoContextFailed",
) -> Dict[str, str]:
    process_instance_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
    current_records: List[Dict[str, Any]] = []
    for record in records:
        if not isinstance(record, dict):
            continue
        if not operation_record_matches_process_instance(record, process_instance_id):
            append_restart_attempt(payload, {
                "stage": "restartContextSkipped" if failure_stage == "restartContextFailed" else "currentTodoContextSkipped",
                "reason": "processInstanceId mismatch",
                "recordProcessInstanceId": mask_identifier(operation_record_process_instance_id(record)),
            })
            continue
        if is_current_operation_task_record(record):
            current_records.append(record)

    if not current_records:
        append_restart_attempt(payload, {
            "stage": failure_stage,
            "reason": "no current task in operationRecords",
        })
        return {}

    selected = select_unique_current_operation_record(payload, current_records, failure_stage)
    if not selected:
        return {}

    task_id = operation_record_task_id(selected)
    current_activity_id = operation_record_activity_id(selected)
    operator_user_id = str(selected.get("operatorUserId") or "").strip()
    task_user_id = extract_operation_record_direct_task_user_id(selected)
    expected_user_id = expected_current_task_user_id(payload)
    user_id = operator_user_id or task_user_id or extract_operation_record_task_user_id(selected) or expected_user_id
    target_activity_id = ""
    if require_target_activity:
        target_activity_id = resolve_return_target_activity_id_from_records(
            payload,
            records,
            current_activity_id,
        )
    missing = []
    if not task_id:
        missing.append("taskId")
    if not current_activity_id:
        missing.append("currentActivityId")
    if not user_id:
        missing.append("userId")
    if require_target_activity and not target_activity_id:
        missing.append("targetActivityId")
    if missing:
        append_restart_attempt(payload, {
            "stage": failure_stage,
            "reason": "missing " + ",".join(missing),
            "taskId": mask_identifier(task_id),
            "currentActivityId": current_activity_id,
            "targetActivityId": target_activity_id,
            "userId": mask_identifier(user_id),
            "operatorUserId": mask_identifier(operator_user_id),
            "taskUserId": mask_identifier(task_user_id),
            "expectedUserId": mask_identifier(expected_user_id),
        })
        return {}

    return {
        "processInstanceId": process_instance_id or operation_record_process_instance_id(selected),
        "taskId": task_id,
        "currentActivityId": current_activity_id,
        "targetActivityId": target_activity_id,
        "userId": user_id,
        "operatorUserId": operator_user_id,
        "taskUserId": task_user_id,
        "operatorName": str(selected.get("operatorName") or ""),
    }


def select_unique_current_operation_record(
    payload: Dict[str, Any],
    records: List[Dict[str, Any]],
    failure_stage: str = "restartContextFailed",
) -> Dict[str, Any]:
    keyed: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for record in records:
        key = (
            operation_record_task_id(record),
            operation_record_activity_id(record),
            extract_operation_record_task_user_id(record),
        )
        keyed[key] = record
    if len(keyed) == 1:
        return next(iter(keyed.values()))
    ai_review_matched = [
        record
        for record in keyed.values()
        if operation_record_is_ai_review_task(record)
    ]
    if len(ai_review_matched) == 1:
        return ai_review_matched[0]
    expected_user_id = expected_current_task_user_id(payload)
    if expected_user_id:
        matched = [
            record
            for record in keyed.values()
            if extract_operation_record_task_user_id(record) == expected_user_id
        ]
        if len(matched) == 1:
            return matched[0]
    append_restart_attempt(payload, {
        "stage": failure_stage,
        "reason": "multiple current tasks in operationRecords",
        "count": len(keyed),
        "expectedUserId": mask_identifier(expected_user_id),
        "aiReviewTaskCount": len(ai_review_matched),
    })
    return {}


def is_current_operation_task_record(record: Dict[str, Any]) -> bool:
    if not is_todo_operation_record(record):
        return False
    if not operation_record_task_id(record):
        return False
    activity_id = operation_record_activity_id(record)
    if not activity_id or is_start_activity_id(activity_id):
        return False
    text = operation_record_state_text(record)
    if any(token in text for token in HISTORICAL_OPERATION_RECORD_TOKENS):
        return False
    return True


def operation_record_is_ai_review_task(record: Dict[str, Any]) -> bool:
    text = " ".join(str(record.get(key) or "") for key in (
        "showName",
        "taskName",
        "activityName",
        "nodeName",
        "name",
    ))
    compact = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", text.lower())
    return any(token in compact for token in (
        "ai自动审查",
        "ai審查",
        "ai审查",
        "aireview",
    ))


def operation_record_state_text(record: Dict[str, Any]) -> str:
    return " ".join(str(record.get(key) or "") for key in (
        "type",
        "taskType",
        "action",
        "actionExt",
        "actionExit",
        "status",
        "taskStatus",
        "activityStatus",
    )).upper()


def expected_current_task_user_id(payload: Dict[str, Any]) -> str:
    return first_non_empty([
        payload.get("flowTaskUserId"),
        payload.get("currentApproverUserId"),
        payload.get("currentTaskUserId"),
        payload.get("taskUserId"),
        payload.get("executorId"),
        payload.get("executorUserId"),
        payload.get("assigneeUserId"),
        payload.get("approverUserId"),
        payload.get("writeUserId"),
    ])


def operation_record_task_id(record: Dict[str, Any]) -> str:
    return first_non_empty([
        record.get("taskId"),
        record.get("dingTaskId"),
        record.get("taskID"),
    ])


def operation_record_activity_id(record: Dict[str, Any]) -> str:
    return first_non_empty([
        record.get("activityId"),
        record.get("currentActivityId"),
        record.get("currentNodeId"),
        record.get("nodeId"),
        record.get("activityCode"),
    ])


def operation_record_process_instance_id(record: Dict[str, Any]) -> str:
    return first_non_empty([
        record.get("processInstanceId"),
        record.get("procInstanceId"),
        record.get("procInstId"),
        record.get("processInstId"),
    ])


def operation_record_matches_process_instance(record: Dict[str, Any], process_instance_id: str) -> bool:
    record_process_id = operation_record_process_instance_id(record)
    return not record_process_id or not process_instance_id or record_process_id == process_instance_id


def resolve_return_target_activity_id_from_records(
    payload: Dict[str, Any],
    records: List[Any],
    current_activity_id: str,
) -> str:
    target = find_submit_activity_id(records, current_activity_id)
    if target:
        return target
    explicit = first_non_empty([
        payload.get("targetActivityId"),
        payload.get("returnTargetActivityId"),
        payload.get("previousActivityId"),
        payload.get("drafterActivityId"),
        payload.get("startActivityId"),
    ])
    if explicit:
        return explicit
    return "sid-restartevent"


def is_non_current_operation_record(record: Dict[str, Any]) -> bool:
    activity_id = first_non_empty([
        record.get("activityId"),
        record.get("currentActivityId"),
        record.get("currentNodeId"),
        record.get("nodeId"),
        record.get("activityCode"),
    ])
    if is_start_activity_id(activity_id):
        return True
    text = " ".join(str(record.get(key) or "") for key in (
        "type",
        "actionExt",
        "actionExit",
        "action",
        "operateType",
        "operationType",
        "status",
        "taskStatus",
        "activityStatus",
        "showName",
        "activityName",
        "taskName",
        "nodeName",
    )).upper()
    if any(token in text for token in ("TODO", "DOING", "RUNNING", "PENDING", "WAITING", "READY")):
        return False
    return any(token in text for token in (
        "HISTORY",
        "COMPLETED",
        "COMPLETE",
        "FINISH",
        "FINISHED",
        "RETURN",
        "RESTART",
        "AGREE",
        "DISAGREE",
        "SUBMIT",
        "START",
        "NEW_PROCESS",
    ))


def is_start_activity_id(activity_id: Any) -> bool:
    text = str(activity_id or "").strip().lower()
    if not text:
        return False
    return text == "sid-restartevent" or "startevent" in text or text in ("start", "start_event")


def query_official_process_instance_candidates(
    payload: Dict[str, Any],
    app_type: str,
    user_id: str,
    system_token: str,
    access_token: str,
) -> List[str]:
    process_ids: List[str] = []
    for search_name, search_json in build_source_search_json_candidates(payload):
        try:
            form_data = fetch_dingtalk_yida_form_instance_ids_by_search(
                payload,
                app_type,
                user_id,
                system_token,
                access_token,
                search_json,
                "formInstanceIds:" + search_name,
            )
            apply_source_form_instance_id_from_lookup_response(payload, form_data)
            process_ids.extend(extract_process_instance_ids_from_response(form_data))
        except Exception as exc:
            payload.setdefault("_warnings", []).append(
                "form instance id lookup failed: {}".format(safe_error(exc, 500))
            )

        try:
            data = fetch_dingtalk_yida_process_instance_ids(
                payload,
                app_type,
                user_id,
                system_token,
                access_token,
                search_json,
                "processInstanceIds:" + search_name,
            )
            process_ids.extend(extract_process_instance_ids_from_response(data))
        except Exception as exc:
            payload.setdefault("_warnings", []).append(
                "process instance id lookup failed: {}".format(safe_error(exc, 500))
            )
    return unique_strings(process_ids)


def apply_source_form_instance_id_from_lookup_response(payload: Dict[str, Any], data: Any) -> None:
    if str(payload.get("sourceFormInstId") or payload.get("formInstId") or "").strip():
        return
    form_inst_ids = extract_form_instance_ids_from_response(data)
    if not form_inst_ids:
        return
    selected = select_best_source_form_instance_id(payload, form_inst_ids)
    if not selected:
        return
    payload["sourceFormInstId"] = selected
    payload["formInstId"] = selected


def select_best_source_form_instance_id(payload: Dict[str, Any], form_inst_ids: List[Any]) -> str:
    candidates = unique_strings(form_inst_ids)
    if not candidates:
        return ""
    if len(candidates) == 1:
        return candidates[0]
    if not env_bool("YIDA_ALLOW_DOCUMENT_NO_ONLY_LOOKUP", False):
        raise ReviewError(
            "AMBIGUOUS_SOURCE_INSTANCE",
            "documentNo matched multiple form instances; sourceFormInstId is required",
        )

    submit_ts = extract_submit_timestamp_ms(payload)
    best_id = ""
    best_rank: Optional[Tuple[int, int, int]] = None
    for index, form_inst_id in enumerate(candidates):
        try:
            data = fetch_dingtalk_yida_form_instance_by_id(payload, form_inst_id)
            rank = rank_source_form_instance_candidate(payload, data, submit_ts, index)
        except Exception as exc:
            payload.setdefault("_warnings", []).append(
                "source form candidate {} skipped: {}".format(mask_identifier(form_inst_id), safe_error(exc, 300))
            )
            continue
        if rank is None:
            continue
        if best_rank is None or rank > best_rank:
            best_rank = rank
            best_id = form_inst_id
            payload["_sourceFormLookupInstance"] = data
    return best_id or candidates[0]


def rank_source_form_instance_candidate(
    payload: Dict[str, Any],
    data: Any,
    submit_ts: int,
    index: int,
) -> Optional[Tuple[int, int, int]]:
    source_form_uuid = str(payload.get("sourceFormUuid") or payload.get("formUuid") or "").strip()
    source_fields = FORM_SOURCE_FIELDS.get(source_form_uuid, {})
    form_data = extract_source_form_data(data, source_fields)
    rank = 0

    if source_form_uuid:
        actual_form_uuid = find_first_value(data, ["sourceFormUuid", "formUuid", "formId", "__masterdata_form_uuid"])
        if actual_form_uuid:
            if actual_form_uuid != source_form_uuid:
                return None
            rank += 50

    document_no = str(payload.get("documentNo") or payload.get("docNo") or payload.get("serialNo") or "").strip()
    if document_no:
        actual_doc_no = ""
        doc_field = source_fields.get("documentNo", "")
        if doc_field and isinstance(form_data, dict):
            actual_doc_no = simple_text_value(form_data.get(doc_field))
        if not actual_doc_no:
            actual_doc_no = find_first_value(data, ["documentNo", "docNo", "serialNo", "serialNumber"])
        if actual_doc_no:
            if actual_doc_no != document_no:
                return None
            rank += 100

    document_title = str(payload.get("documentTitle") or "").strip()
    if document_title:
        actual_title = ""
        title_field = source_fields.get("documentTitle", "")
        if title_field and isinstance(form_data, dict):
            actual_title = simple_text_value(form_data.get(title_field))
        if actual_title:
            if actual_title == document_title:
                rank += 30
            elif actual_title in document_title or document_title in actual_title:
                rank += 15

    instance_ts = extract_instance_timestamp_ms(data)
    if submit_ts and instance_ts:
        time_rank = -abs(submit_ts - instance_ts)
    elif instance_ts:
        time_rank = instance_ts
    else:
        time_rank = 0
    return (rank, time_rank, -index)


def extract_submit_timestamp_ms(payload: Dict[str, Any]) -> int:
    for key in (
        "submitTimestamp",
        "submitTime",
        "modifiedAt",
        "form_inst_modified_time",
        "formInstModifiedTime",
        "eventTime",
    ):
        timestamp = parse_timestamp_ms(payload.get(key))
        if timestamp:
            return timestamp
    request_id = str(payload.get("requestId") or "")
    matches = re.findall(r"(\d{10,13})", request_id)
    if matches:
        return normalize_timestamp_ms(to_int(matches[-1]))
    return 0


def extract_instance_timestamp_ms(data: Any) -> int:
    timestamp = find_first_value(data, [
        "form_inst_modified_time",
        "formInstModifiedTime",
        "modifiedTime",
        "gmtModified",
        "updateTime",
        "$updatedAt",
        "form_inst_create_time",
        "formInstCreateTime",
        "createTime",
        "gmtCreate",
        "$createdAt",
    ])
    return parse_timestamp_ms(timestamp)


def parse_timestamp_ms(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return normalize_timestamp_ms(int(value))
    text = str(value or "").strip()
    if not text:
        return 0
    if re.fullmatch(r"\d{10,13}", text):
        return normalize_timestamp_ms(to_int(text))
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return int(parsed.timestamp() * 1000)
    except (TypeError, ValueError):
        return 0


def normalize_timestamp_ms(value: int) -> int:
    if value <= 0:
        return 0
    if value < 100000000000:
        return value * 1000
    return value


def build_source_search_json_candidates(payload: Dict[str, Any]) -> List[Tuple[str, str]]:
    source_form_uuid = str(payload.get("sourceFormUuid") or payload.get("formUuid") or "").strip()
    source_inst_id = str(payload.get("sourceFormInstId") or payload.get("formInstId") or "").strip()
    document_no = str(payload.get("documentNo") or "").strip()
    source_fields = FORM_SOURCE_FIELDS.get(source_form_uuid, {})
    candidates: List[Tuple[str, Dict[str, Any]]] = []
    if source_inst_id:
        candidates.extend([
            ("formInstId", {"formInstId": source_inst_id}),
            ("formInstanceId", {"formInstanceId": source_inst_id}),
            ("masterFormInstId", {"__masterdata_form_inst_id": source_inst_id}),
        ])
    doc_field = source_fields.get("documentNo", "")
    if (
        document_no
        and doc_field
        and (
            not source_inst_id
            or env_bool("YIDA_ALLOW_DOCUMENT_NO_SEARCH_WITH_SOURCE_ID", False)
        )
    ):
        candidates.append(("documentNo", {doc_field: document_no}))
    result: List[Tuple[str, str]] = []
    seen: set = set()
    for name, value in candidates:
        text = json.dumps(value, ensure_ascii=False)
        if text in seen:
            continue
        seen.add(text)
        result.append((name, text))
    return result


def fetch_dingtalk_yida_process_instance_ids(
    payload: Dict[str, Any],
    app_type: str,
    user_id: str,
    system_token: str,
    access_token: str,
    search_field_json: str,
    action: str,
) -> Dict[str, Any]:
    form_uuid = str(payload.get("sourceFormUuid") or payload.get("formUuid") or "").strip()
    if not form_uuid:
        raise ReviewError("PARAM_MISSING", "sourceFormUuid is required for process instance lookup")
    body = {
        "appType": app_type,
        "systemToken": system_token,
        "userId": user_id,
        "formUuid": form_uuid,
        "language": str(payload.get("language") or "zh_CN"),
        "pageSize": "10",
        "pageNumber": "1",
        "instanceStatus": str(payload.get("instanceStatus") or "RUNNING"),
        "searchFieldJson": search_field_json,
    }
    return dingtalk_yida_openapi_request(
        payload,
        "POST",
        resolve_dingtalk_yida_process_instance_ids_url(),
        body,
        action,
        access_token,
    )


def fetch_dingtalk_yida_form_instance_ids_by_search(
    payload: Dict[str, Any],
    app_type: str,
    user_id: str,
    system_token: str,
    access_token: str,
    search_field_json: str,
    action: str,
) -> Dict[str, Any]:
    form_uuid = str(payload.get("sourceFormUuid") or payload.get("formUuid") or "").strip()
    if not form_uuid:
        raise ReviewError("PARAM_MISSING", "sourceFormUuid is required for form instance lookup")
    body = {
        "systemToken": system_token,
        "userId": user_id,
        "language": str(payload.get("language") or "zh_CN"),
        "searchFieldJson": search_field_json,
        "useAlias": False,
    }
    return dingtalk_yida_openapi_request(
        payload,
        "POST",
        with_query_params(
            resolve_dingtalk_yida_form_instance_ids_url(app_type, form_uuid),
            {"pageNumber": "1", "pageSize": "50"},
        ),
        body,
        action,
        access_token,
    )


def fetch_dingtalk_yida_form_instances_by_ids(
    payload: Dict[str, Any],
    form_uuid: str,
    form_instance_ids: List[str],
    app_type: str,
    user_id: str,
    system_token: str,
    access_token: str,
    action: str,
) -> Dict[str, Any]:
    normalized_ids = unique_strings(list(form_instance_ids or []))[:50]
    if not form_uuid:
        raise ReviewError("PARAM_MISSING", "formUuid is required for form instance detail lookup")
    if not normalized_ids:
        return {"success": True, "result": []}
    body = {
        "appType": app_type,
        "systemToken": system_token,
        "userId": user_id,
        "language": str(payload.get("language") or "zh_CN"),
        "formUuid": form_uuid,
        "formInstanceIdList": normalized_ids,
        "needFormInstanceValue": True,
    }
    return dingtalk_yida_openapi_request(
        payload,
        "POST",
        resolve_dingtalk_yida_form_instances_query_url(),
        body,
        action,
        access_token,
    )


def extract_process_instance_ids_from_response(data: Any) -> List[str]:
    process_ids: List[str] = []
    rows = normalize_rows(data)
    for row in rows:
        if isinstance(row, str):
            process_ids.append(row)
        else:
            process_id = find_first_value(row, ["processInstanceId", "procInsId", "procInstId", "processInstId"])
            if process_id:
                process_ids.append(process_id)
    if not process_ids:
        process_id = find_first_value(data, ["processInstanceId", "procInsId", "procInstId", "processInstId"])
        if process_id:
            process_ids.append(process_id)
    return unique_strings(process_ids)


def extract_form_instance_ids_from_response(data: Any) -> List[str]:
    form_inst_ids: List[str] = []
    rows = normalize_rows(data)
    for row in rows:
        if isinstance(row, str):
            form_inst_ids.append(row)
        else:
            form_inst_id = find_first_value(row, [
                "sourceFormInstId",
                "formInstId",
                "formInstanceId",
                "instanceId",
                "__masterdata_form_inst_id",
            ])
            if form_inst_id:
                form_inst_ids.append(form_inst_id)
    if not form_inst_ids:
        form_inst_id = find_first_value(data, [
            "sourceFormInstId",
            "formInstId",
            "formInstanceId",
            "instanceId",
            "__masterdata_form_inst_id",
        ])
        if form_inst_id:
            form_inst_ids.append(form_inst_id)
    return unique_strings(form_inst_ids)


def unique_strings(values: List[Any]) -> List[str]:
    result: List[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def flow_runtime_context_ready(payload: Dict[str, Any], require_activity: bool) -> bool:
    if not str(payload.get("taskId") or "").strip():
        return False
    if not str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip():
        return False
    if require_activity and not str(
        payload.get("currentActivityId")
        or payload.get("activityId")
        or payload.get("currentNodeId")
        or ""
    ).strip():
        return False
    return True


def flow_task_user_ready(payload: Dict[str, Any]) -> bool:
    return bool(resolve_flow_action_user_id(payload))


def resolve_flow_action_user_id(payload: Dict[str, Any]) -> str:
    return first_non_empty([
        payload.get("flowTaskUserId"),
        payload.get("currentApproverUserId"),
        payload.get("operateUserId"),
        payload.get("userId"),
        env_value("YIDA_FLOW_ACTION_USER_ID", ""),
    ])


def dingtalk_yida_flow_action_context(payload: Dict[str, Any]) -> Tuple[str, str, str, str]:
    app_type = str(payload.get("appType") or APP_TYPE_DEFAULT).strip()
    user_id = resolve_flow_action_user_id(payload)
    system_token = env_value("YIDA_SYSTEM_TOKEN", "")
    if not app_type:
        raise ReviewError("PARAM_MISSING", "appType is required")
    if not user_id:
        raise ReviewError("PARAM_MISSING", "flow task approver userId missing")
    if not system_token:
        raise ReviewError("ENV_MISSING", "YIDA_SYSTEM_TOKEN is not configured")
    return app_type, user_id, system_token, get_dingtalk_access_token()


def safe_complete_flow_task(payload: Dict[str, Any], route_decision: str, remark: str) -> str:
    try:
        return complete_flow_task(payload, route_decision, remark)
    except Exception as err:
        return "flow task handling failed: " + safe_error(err)


def return_flow_task(payload: Dict[str, Any], remark: str, todo_context: Optional[Dict[str, str]] = None) -> str:
    if todo_context:
        apply_current_todo_context(payload, todo_context)
    else:
        prepare_restart_context(payload)

    task_id = str(payload.get("taskId") or "").strip()
    process_instance_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
    current_activity_id = str(
        payload.get("currentActivityId")
        or payload.get("activityId")
        or payload.get("currentNodeId")
        or ""
    ).strip()
    user_id = resolve_flow_action_user_id(payload)
    system_token = env_value("YIDA_SYSTEM_TOKEN", "")

    if not task_id or not process_instance_id:
        return "taskId/processInstanceId missing; flow task was not returned"
    if not current_activity_id:
        return "currentActivityId missing; flow task was not returned"
    if not user_id:
        return "flow task approver userId missing; flow task was not returned"
    if not str(payload.get("targetActivityId") or "").strip():
        return "targetActivityId missing; flow task was not returned"
    if not system_token:
        return "YIDA_SYSTEM_TOKEN missing; flow task was not returned"

    try:
        return dingtalk_yida_restart_instance(
            payload,
            task_id,
            process_instance_id,
            current_activity_id,
            user_id,
            system_token,
            remark,
        )
    except Exception as err:
        if should_retry_flow_action_with_fresh_context(err, payload):
            payload["_flowActionContextRetried"] = True
            append_restart_attempt(payload, {
                "stage": "flowContextRefresh",
                "reason": "not current approver",
            })
            clear_flow_runtime_context(payload)
            fresh_context = resolve_current_todo_context(payload)
            apply_current_todo_context(payload, fresh_context)
            task_id = str(payload.get("taskId") or "").strip()
            process_instance_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
            current_activity_id = str(
                payload.get("currentActivityId")
                or payload.get("activityId")
                or payload.get("currentNodeId")
                or ""
            ).strip()
            user_id = resolve_flow_action_user_id(payload)
            if task_id and process_instance_id and current_activity_id and user_id:
                try:
                    return dingtalk_yida_restart_instance(
                        payload,
                        task_id,
                        process_instance_id,
                        current_activity_id,
                        user_id,
                        system_token,
                        remark,
                    )
                except Exception as retry_err:
                    return "DingTalk Yida restartInstance failed after context refresh: " + safe_error(retry_err, 1200)
        return "DingTalk Yida restartInstance failed: " + safe_error(err, 1200)


def prepare_restart_context(payload: Dict[str, Any]) -> None:
    clear_flow_runtime_context(payload)
    append_flow_id_diagnostics(payload, "before")
    try:
        resolve_official_process_context(payload, True)
    except Exception as exc:
        payload.setdefault("_warnings", []).append(
            "restart process context refresh failed: {}".format(safe_error(exc, 500))
        )
    append_flow_id_diagnostics(payload, "after")

    process_instance_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
    if not process_instance_id:
        return
    try:
        app_type, query_user_id, system_token, access_token = dingtalk_yida_openapi_context(payload)
        data = fetch_dingtalk_yida_operation_records(
            payload,
            process_instance_id,
            query_user_id,
            system_token,
            access_token,
        )
        apply_restart_context(payload, resolve_restart_context_from_operation_records(payload, normalize_rows(data)))
    except Exception as exc:
        payload.setdefault("_warnings", []).append(
            "restart operationRecords context failed: {}".format(safe_error(exc, 500))
        )


def apply_restart_context(payload: Dict[str, Any], context: Dict[str, str]) -> None:
    if not context:
        return
    payload["processInstanceId"] = context.get("processInstanceId") or payload.get("processInstanceId")
    payload["taskId"] = context["taskId"]
    payload["currentActivityId"] = context["currentActivityId"]
    payload["targetActivityId"] = context["targetActivityId"]
    payload["flowTaskUserId"] = context["userId"]
    append_restart_attempt(payload, {
        "stage": "restartContextSelected",
        "processInstanceId": mask_identifier(str(payload.get("processInstanceId") or "")),
        "taskId": mask_identifier(context.get("taskId") or ""),
        "currentActivityId": context.get("currentActivityId") or "",
        "targetActivityId": context.get("targetActivityId") or "",
        "userId": mask_identifier(context.get("userId") or ""),
        "operatorUserId": mask_identifier(context.get("operatorUserId") or ""),
        "operatorName": context.get("operatorName") or "",
    })


def append_flow_id_diagnostics(payload: Dict[str, Any], timing: str) -> None:
    source_form_inst_id = str(payload.get("sourceFormInstId") or payload.get("formInstId") or "").strip()
    request_id_uuid = process_id_from_request_id(payload)
    selected_process_id, selected_process_source = selected_flow_process_instance_id(payload)
    current_process_value = first_non_empty([
        payload.get("processInstanceId"),
        payload.get("procInsId"),
        payload.get("procInstanceId"),
        payload.get("procInstId"),
    ])
    declared_process_source = str(payload.get("processInstanceIdSource") or "").strip()
    if timing == "before":
        payload["_flowActionProcessInstanceIdFromPayload"] = current_process_value
        if declared_process_source:
            payload["_flowActionProcessInstanceIdSourceFromPayload"] = declared_process_source
    process_from_payload = first_non_empty([
        payload.get("_flowActionProcessInstanceIdFromPayload"),
        current_process_value,
    ])
    source_from_payload = str(payload.get("_flowActionProcessInstanceIdSourceFromPayload") or declared_process_source or "").strip()
    detail_url_process_id = process_id_from_detail_url(payload)
    resolved_process_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
    if detail_url_process_id and detail_url_process_id == resolved_process_id:
        process_source = "detailUrl"
    elif source_from_payload and process_from_payload and process_from_payload == resolved_process_id:
        process_source = source_from_payload
    elif process_from_payload and process_from_payload == resolved_process_id:
        process_source = "payload.processInstanceId"
    elif resolved_process_id:
        process_source = "resolved_by_sourceFormInstId"
    else:
        process_source = selected_process_source or "missing"
    append_restart_attempt(payload, {
        "stage": "idDiagnosticsBeforeFlowAction" if timing == "before" else "idDiagnosticsAfterFlowAction",
        "requestIdUuid": mask_identifier(request_id_uuid),
        "sourceFormInstId": mask_identifier(source_form_inst_id),
        "processInstanceIdFromPayload": mask_identifier(str(process_from_payload or "")),
        "resolvedProcessInstanceId": mask_identifier(resolved_process_id),
        "processInstanceIdSource": process_source,
        "selectedProcessInstanceIdForFlow": mask_identifier(selected_process_id),
        "selectedProcessInstanceIdSource": selected_process_source,
        "processEqualsSourceFormInstId": bool(source_form_inst_id and selected_process_id and source_form_inst_id == selected_process_id),
        "willCallProcessApi": bool(selected_process_id or resolved_process_id),
    })


def should_retry_flow_action_with_fresh_context(err: Exception, payload: Dict[str, Any]) -> bool:
    if payload.get("_flowActionContextRetried"):
        return False
    text = safe_error(err, 1200)
    return (
        "不是流程当前审批人" in text
        or "not current approver" in text.lower()
        or "current approver" in text.lower()
    )


def clear_flow_runtime_context(payload: Dict[str, Any]) -> None:
    for key in (
        "taskId",
        "dingTaskId",
        "currentActivityId",
        "activityId",
        "currentNodeId",
        "flowTaskUserId",
        "currentApproverUserId",
        "operateUserId",
    ):
        payload.pop(key, None)


def resolve_return_target_activity_id(
    payload: Dict[str, Any],
    current_activity_id: str,
    user_id: str = "",
    system_token: str = "",
    access_token: str = "",
) -> str:
    explicit = first_non_empty([
        payload.get("targetActivityId"),
        payload.get("returnTargetActivityId"),
        payload.get("previousActivityId"),
        payload.get("drafterActivityId"),
        payload.get("startActivityId"),
    ])
    if explicit:
        return explicit

    records = fetch_operation_records(payload, user_id, system_token, access_token)
    if records:
        target = find_submit_activity_id(records, current_activity_id)
        if target:
            return target
        target = find_previous_activity_id(records, current_activity_id)
        if target:
            return target

    return "sid-restartevent"


def fetch_operation_records(
    payload: Dict[str, Any],
    user_id: str = "",
    system_token: str = "",
    access_token: str = "",
) -> List[Any]:
    process_instance_id = str(payload.get("processInstanceId") or payload.get("procInstId") or "").strip()
    if not process_instance_id:
        return []
    try:
        if not user_id or not system_token or not access_token:
            _, resolved_user_id, resolved_system_token, resolved_access_token = dingtalk_yida_flow_action_context(payload)
            user_id = user_id or resolved_user_id
            system_token = system_token or resolved_system_token
            access_token = access_token or resolved_access_token
        data = fetch_dingtalk_yida_operation_records(payload, process_instance_id, user_id, system_token, access_token)
        return normalize_rows(data)
    except Exception as exc:
        payload.setdefault("_warnings", []).append(
            "official operationRecords target lookup failed: {}".format(safe_error(exc, 500))
        )
        return []


def find_submit_activity_id(records: List[Any], current_activity_id: str) -> str:
    for record in records:
        if not isinstance(record, dict):
            continue
        activity_id = operation_record_activity_id(record)
        if not activity_id or activity_id == current_activity_id:
            continue
        if is_submit_operation_record(record):
            return activity_id
    return ""


def is_submit_operation_record(record: Dict[str, Any]) -> bool:
    text = operation_record_state_text(record)
    operate_type = str(record.get("operateType") or record.get("operationType") or "").upper()
    return (
        "NEW_PROCESS" in text
        or "SUBMIT" in text
        or operate_type in ("NEW_PROCESS", "SUBMIT")
        or is_start_activity_id(operation_record_activity_id(record))
    )


def find_previous_activity_id(records: List[Any], current_activity_id: str) -> str:
    previous = ""
    for record in records:
        if not isinstance(record, dict):
            continue
        activity_id = str(record.get("activityId") or "").strip()
        if not activity_id:
            continue
        if activity_id == current_activity_id:
            return previous
        if str(record.get("type") or "").upper() in ("HISTORY", "FINISH", "COMPLETED"):
            previous = activity_id
    return previous


def dingtalk_yida_restart_instance(
    payload: Dict[str, Any],
    task_id: str,
    process_instance_id: str,
    current_activity_id: str,
    user_id: str,
    system_token: str,
    remark: str,
) -> str:
    app_type = str(payload.get("appType") or APP_TYPE_DEFAULT)
    try:
        token = get_dingtalk_access_token()
    except Exception as err:
        if truthy(payload.get("debugReturn")):
            append_restart_attempt(payload, {
                "stage": "accessToken",
                "diagnostics": dingtalk_token_debug_info(),
                "error": safe_error(err),
            })
        raise
    target_activity_id = resolve_return_target_activity_id(
        payload,
        current_activity_id,
        user_id,
        system_token,
        token,
    )
    body: Dict[str, Any] = {
        "appType": app_type,
        "systemToken": system_token,
        "userId": user_id,
        "procInstanceId": process_instance_id,
        "taskId": str(task_id),
        "currentActivityId": current_activity_id,
        "remark": remark,
    }
    source_form_uuid = str(payload.get("sourceFormUuid") or payload.get("formUuid") or "").strip()
    if source_form_uuid:
        body["formUuid"] = source_form_uuid
    if target_activity_id:
        body["targetActivityId"] = target_activity_id
    env_profile = first_non_empty([
        payload.get("envProfile"),
        env_value("DINGTALK_YIDA_ENV_PROFILE", ""),
    ])
    if env_profile:
        body["envProfile"] = env_profile

    url = resolve_dingtalk_yida_restart_instance_url()
    headers = {
        "Content-Type": "application/json",
        "x-acs-dingtalk-access-token": token,
    }

    if truthy(payload.get("debugReturn")):
        append_restart_attempt(payload, {
            "stage": "accessToken",
            "diagnostics": dingtalk_token_debug_info(),
        })
    restart_attempt = {
        "stage": "restartInstance",
        "method": "POST",
        "url": url,
        "requestShape": sorted(body.keys()),
    }
    if truthy(payload.get("debugReturn")):
        restart_attempt["requestPreview"] = restart_instance_debug_preview(body)
    append_restart_attempt(payload, restart_attempt)

    resp = None
    last_error: Optional[Exception] = None
    for attempt in range(2):
        try:
            resp = http_post(url, headers=headers, json_body=body, timeout_seconds=HTTP_TIMEOUT_SECONDS)
            break
        except Exception as exc:
            last_error = exc
            if attempt == 0:
                time.sleep(1)
                continue
    if resp is None:
        raise ReviewError("DINGTALK_YIDA_RESTART_HTTP_ERROR", "restartInstance request failed") from last_error
    if resp.status_code >= 400:
        append_restart_attempt(payload, {
            "stage": "restartInstance",
            "statusCode": resp.status_code,
            "contentType": response_content_type(resp),
            "responsePreview": response_body_preview(resp),
        })
        raise ReviewError("DINGTALK_YIDA_RESTART_HTTP_ERROR", "restartInstance POST {} HTTP {}{}".format(url, resp.status_code, response_body_suffix(resp)))
    try:
        data = resp.json()
    except json.JSONDecodeError as exc:
        append_restart_attempt(payload, {
            "stage": "restartInstance",
            "statusCode": resp.status_code,
            "contentType": response_content_type(resp),
            "result": "non_json",
        })
        raise ReviewError("DINGTALK_YIDA_RESTART_BAD_RESPONSE", "restartInstance returned non-JSON response{}".format(response_content_type_suffix(resp))) from exc
    try:
        ensure_dingtalk_openapi_success(data, "restartInstance")
    except ReviewError as exc:
        append_restart_attempt(payload, {
            "stage": "restartInstance",
            "statusCode": resp.status_code,
            "result": "error",
            "error": safe_error(exc),
        })
        raise
    append_restart_attempt(payload, {
        "stage": "restartInstance",
        "statusCode": resp.status_code,
        "result": "success",
    })

    verification = verify_restart_instance_effect(payload, task_id, process_instance_id, current_activity_id, user_id, system_token, token)
    if verification == "changed":
        return ""
    if verification.startswith("incomplete:"):
        return "restartInstance completed; verification incomplete: " + verification[len("incomplete:"):].strip()
    raise ReviewError("DINGTALK_YIDA_RESTART_NO_EFFECT", "restartInstance returned success but flow task did not change")


def resolve_dingtalk_yida_restart_instance_url() -> str:
    configured = env_value("DINGTALK_YIDA_RESTART_INSTANCE_URL", "")
    if configured:
        if configured.startswith("http://") or configured.startswith("https://"):
            return configured
        base_url = env_value("DINGTALK_WORKFLOW_API_BASE", "https://api.dingtalk.com").rstrip("/")
        return base_url + "/" + configured.lstrip("/")
    base_url = env_value("DINGTALK_WORKFLOW_API_BASE", "https://api.dingtalk.com").rstrip("/")
    return base_url + "/v2.0/yida/processes/instances/restartInstance"


def resolve_dingtalk_yida_operation_records_url() -> str:
    configured = env_value("DINGTALK_YIDA_OPERATION_RECORDS_URL", "")
    if configured:
        if configured.startswith("http://") or configured.startswith("https://"):
            return configured
        base_url = env_value("DINGTALK_WORKFLOW_API_BASE", "https://api.dingtalk.com").rstrip("/")
        return base_url + "/" + configured.lstrip("/")
    base_url = env_value("DINGTALK_WORKFLOW_API_BASE", "https://api.dingtalk.com").rstrip("/")
    return base_url + "/v1.0/yida/processes/operationRecords"


def resolve_dingtalk_yida_process_instance_info_url(process_instance_id: str) -> str:
    configured = env_value("DINGTALK_YIDA_PROCESS_INSTANCE_INFO_URL", "")
    encoded_id = quote(str(process_instance_id or ""), safe="")
    if configured:
        if "{processInstanceId}" in configured:
            return configured.replace("{processInstanceId}", encoded_id)
        if configured.startswith("http://") or configured.startswith("https://"):
            return configured.rstrip("/") + "/" + encoded_id
        base_url = env_value("DINGTALK_WORKFLOW_API_BASE", "https://api.dingtalk.com").rstrip("/")
        return base_url + "/" + configured.strip("/").replace("{processInstanceId}", encoded_id)
    base_url = env_value("DINGTALK_WORKFLOW_API_BASE", "https://api.dingtalk.com").rstrip("/")
    return base_url + "/v1.0/yida/processes/instancesInfos/" + encoded_id


def resolve_dingtalk_yida_form_instances_query_url() -> str:
    configured = env_value("DINGTALK_YIDA_FORM_INSTANCES_QUERY_URL", "")
    if configured:
        return normalize_dingtalk_openapi_url(configured)
    return normalize_dingtalk_openapi_url("/v1.0/yida/forms/instances/ids/query")


def resolve_dingtalk_yida_process_instance_ids_url() -> str:
    configured = env_value("DINGTALK_YIDA_PROCESS_INSTANCE_IDS_URL", "")
    if configured:
        return normalize_dingtalk_openapi_url(configured)
    return DINGTALK_YIDA_PROCESS_INSTANCE_IDS_URL


def resolve_dingtalk_yida_form_instance_ids_url(app_type: str, form_uuid: str) -> str:
    configured = env_value("DINGTALK_YIDA_FORM_INSTANCE_IDS_URL", "")
    if configured:
        text = str(configured)
        text = text.replace("{appType}", quote(str(app_type or ""), safe=""))
        text = text.replace("{formUuid}", quote(str(form_uuid or ""), safe=""))
        return normalize_dingtalk_openapi_url(text)
    return normalize_dingtalk_openapi_url(
        "/v2.0/yida/forms/instances/ids/{}/{}".format(
            quote(str(app_type or ""), safe=""),
            quote(str(form_uuid or ""), safe=""),
        )
    )


def with_query_params(url: str, params: Dict[str, Any]) -> str:
    query = urlencode({key: value for key, value in dict(params or {}).items() if str(value or "").strip()})
    if not query:
        return url
    separator = "&" if "?" in url else "?"
    return url + separator + query


def normalize_dingtalk_openapi_url(path_or_url: str) -> str:
    text = str(path_or_url or "").strip()
    if not text:
        text = "/"
    if text.startswith("http://") or text.startswith("https://"):
        return text
    if text.startswith("api.dingtalk.com/"):
        return "https://" + text
    base_url = env_value("DINGTALK_WORKFLOW_API_BASE", "https://api.dingtalk.com").rstrip("/")
    if base_url.endswith("/api.dingtalk.com"):
        base_url = "https://api.dingtalk.com"
    return base_url + "/" + text.lstrip("/")


def append_restart_attempt(payload: Dict[str, Any], attempt: Dict[str, Any]) -> None:
    attempts = payload.setdefault("_restartAttempts", [])
    if isinstance(attempts, list):
        attempts.append(sanitize_restart_attempt(attempt))


def restart_instance_debug_preview(body: Dict[str, Any]) -> Dict[str, Any]:
    preview = dict(body)
    if preview.get("systemToken"):
        system_token = str(preview.get("systemToken") or "")
        preview["systemToken"] = mask_identifier(system_token)
        preview["systemTokenLength"] = len(system_token)
    if preview.get("userId"):
        preview["userId"] = mask_identifier(str(preview.get("userId") or ""))
    return preview


def sanitize_restart_attempt(attempt: Dict[str, Any]) -> Dict[str, Any]:
    sanitized: Dict[str, Any] = {}
    for key, value in attempt.items():
        sanitized[key] = sanitize_restart_attempt_value(value)
    return sanitized


def sanitize_restart_attempt_value(value: Any) -> Any:
    if isinstance(value, str):
        return redact_sensitive_text(value)
    if isinstance(value, dict):
        return {str(key): sanitize_restart_attempt_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [sanitize_restart_attempt_value(item) for item in value[:50]]
    return value


def response_content_type(resp: Any) -> str:
    headers = getattr(resp, "headers", None)
    if isinstance(headers, dict):
        return str(headers.get("content-type") or headers.get("Content-Type") or "")
    return ""


def response_body_preview(resp: Any, max_length: int = 500) -> str:
    text = ""
    try:
        value = getattr(resp, "text", "")
        if callable(value):
            value = value()
        text = str(value or "")
    except Exception:
        text = ""
    if not text:
        try:
            content = getattr(resp, "content", b"")
            if isinstance(content, bytes):
                text = content.decode("utf-8", errors="replace")
            else:
                text = str(content or "")
        except Exception:
            text = ""
    if not text:
        return ""
    text = redact_secret_text(text.strip())
    return text[:max_length]


def response_body_suffix(resp: Any) -> str:
    preview = response_body_preview(resp, 300)
    if not preview:
        return ""
    return "; response=" + preview


def verify_restart_instance_effect(
    payload: Dict[str, Any],
    task_id: str,
    process_instance_id: str,
    current_activity_id: str,
    user_id: str,
    system_token: str,
    access_token: str,
) -> str:
    if not env_bool("YIDA_RESTART_VERIFY_ENABLED", True):
        return "changed"
    current_task_id = str(task_id or "")
    last_error = ""
    for attempt in range(3):
        if attempt:
            time.sleep(1)
        try:
            data = fetch_dingtalk_yida_operation_records(payload, process_instance_id, user_id, system_token, access_token)
            records = normalize_rows(data)
            if not records:
                last_error = "operationRecords returned no records"
                continue
        except Exception as exc:
            last_error = safe_error(exc, 500)
            continue
        if has_return_operation_record(records, current_task_id, current_activity_id):
            append_restart_attempt(payload, {"stage": "operationRecords", "result": "changed"})
            return "changed"
        if not has_same_todo_task(records, current_task_id, current_activity_id):
            append_restart_attempt(payload, {"stage": "operationRecords", "result": "changed"})
            return "changed"
    append_restart_attempt(payload, {"stage": "operationRecords", "result": "unchanged", "error": last_error})
    if last_error:
        return "incomplete: " + last_error
    return "unchanged"


def verify_execute_task_effect(
    payload: Dict[str, Any],
    task_id: str,
    process_instance_id: str,
    current_activity_id: str,
    user_id: str,
    system_token: str,
    access_token: str,
) -> str:
    if not env_bool("YIDA_EXECUTE_VERIFY_ENABLED", True):
        append_restart_attempt(payload, {
            "stage": "flowChanged",
            "action": "executeTask",
            "result": True,
            "verifySkipped": True,
        })
        return "changed"
    last_error = ""
    for attempt in range(3):
        if attempt:
            time.sleep(1)
        try:
            data = fetch_dingtalk_yida_operation_records(payload, process_instance_id, user_id, system_token, access_token)
            records = normalize_rows(data)
            current_todo_records = [
                record for record in records
                if isinstance(record, dict) and is_current_operation_task_record(record)
            ]
            flow_changed = bool(records) and not has_same_todo_task(records, task_id, current_activity_id)
            append_restart_attempt(payload, {
                "stage": "operationRecordsAfterExecute",
                "attempt": attempt + 1,
                "recordCount": len(records),
                "currentTodoCount": len(current_todo_records),
                "currentTodoSummaries": summarize_operation_records(current_todo_records, 8),
                "flowChanged": flow_changed,
            })
            append_restart_attempt(payload, {
                "stage": "flowChanged",
                "action": "executeTask",
                "attempt": attempt + 1,
                "result": flow_changed,
                "taskId": mask_identifier(str(task_id or "")),
                "activityId": current_activity_id,
            })
            if flow_changed:
                return "changed"
            if not records:
                last_error = "operationRecords returned no records"
        except Exception as exc:
            last_error = safe_error(exc, 500)
            append_restart_attempt(payload, {
                "stage": "operationRecordsAfterExecute",
                "attempt": attempt + 1,
                "result": "error",
                "error": last_error,
                "flowChanged": False,
            })
    if last_error:
        return "incomplete: " + last_error
    return "unchanged"


def fetch_dingtalk_yida_operation_records(
    payload: Dict[str, Any],
    process_instance_id: str,
    user_id: str,
    system_token: str,
    access_token: str,
) -> Dict[str, Any]:
    app_type = str(payload.get("appType") or APP_TYPE_DEFAULT)
    language = str(payload.get("language") or "zh_CN")
    url = resolve_dingtalk_yida_operation_records_url()
    params = {
        "appType": app_type,
        "systemToken": system_token,
        "userId": user_id,
        "language": language,
        "processInstanceId": process_instance_id,
    }
    openapi_env = first_non_empty([
        payload.get("env"),
        payload.get("openApiEnv"),
        payload.get("dingtalkEnv"),
        payload.get("envProfile"),
        env_value("DINGTALK_YIDA_ENV", ""),
        "vpc",
    ])
    if openapi_env:
        params["env"] = openapi_env
    headers = {
        "Content-Type": "application/json",
        "x-acs-dingtalk-access-token": access_token,
    }
    append_restart_attempt(payload, {
        "stage": "operationRecords",
        "method": "GET",
        "url": url,
        "queryShape": sorted(params.keys()),
        "env": params.get("env", ""),
        "processInstanceId": mask_identifier(process_instance_id),
        "userId": mask_identifier(user_id),
    })
    resp = http_get(url, headers=headers, params=params, timeout_seconds=HTTP_TIMEOUT_SECONDS)
    if resp.status_code >= 400:
        append_restart_attempt(payload, {
            "stage": "operationRecords",
            "statusCode": resp.status_code,
            "contentType": response_content_type(resp),
            "responsePreview": response_body_preview(resp),
        })
        raise ReviewError("DINGTALK_YIDA_OPERATION_RECORDS_HTTP_ERROR", "operationRecords GET {} HTTP {}{}".format(url, resp.status_code, response_body_suffix(resp)))
    try:
        data = resp.json()
    except json.JSONDecodeError as exc:
        append_restart_attempt(payload, {
            "stage": "operationRecords",
            "statusCode": resp.status_code,
            "contentType": response_content_type(resp),
            "result": "non_json",
        })
        raise ReviewError("DINGTALK_YIDA_OPERATION_RECORDS_BAD_RESPONSE", "operationRecords returned non-JSON response{}".format(response_content_type_suffix(resp))) from exc
    ensure_dingtalk_openapi_success(data, "operationRecords")
    records = normalize_rows(data)
    current_todo_records = [
        record
        for record in records
        if isinstance(record, dict) and is_current_operation_task_record(record)
    ]
    append_restart_attempt(payload, {
        "stage": "operationRecords",
        "statusCode": resp.status_code,
        "result": "success",
        "recordCount": len(records),
        "currentTodoCount": len(current_todo_records),
        "currentTodoSummaries": summarize_operation_records(current_todo_records, 8),
    })
    return data


def fetch_dingtalk_yida_process_instance(payload: Dict[str, Any], process_instance_id: str) -> Dict[str, Any]:
    app_type = str(payload.get("appType") or APP_TYPE_DEFAULT)
    language = str(payload.get("language") or "zh_CN")
    user_id = first_non_empty([
        payload.get("userId"),
        payload.get("operateUserId"),
        payload.get("triggerUserId"),
        env_value("YIDA_USER_ID", ""),
    ])
    system_token = env_value("YIDA_SYSTEM_TOKEN", "")
    if not process_instance_id:
        raise ReviewError("PARAM_MISSING", "processInstanceId is required")
    if not user_id:
        raise ReviewError("PARAM_MISSING", "YIDA_USER_ID or triggerUserId is required")
    if not system_token:
        raise ReviewError("ENV_MISSING", "YIDA_SYSTEM_TOKEN is not configured")

    access_token = get_dingtalk_access_token()
    url = resolve_dingtalk_yida_process_instance_info_url(process_instance_id)
    params = {
        "appType": app_type,
        "systemToken": system_token,
        "userId": user_id,
        "language": language,
    }
    headers = {
        "Content-Type": "application/json",
        "x-acs-dingtalk-access-token": access_token,
    }
    append_restart_attempt(payload, {
        "stage": "processInstanceInfo",
        "method": "GET",
        "url": url,
        "queryShape": sorted(params.keys()),
    })

    retry_delays = parse_retry_delays(env_value("DINGTALK_YIDA_SOURCE_INSTANCE_RETRY_SECONDS", "1,2,3"))
    max_attempts = len(retry_delays) + 1
    last_error = ""
    for attempt in range(max_attempts):
        if attempt:
            time.sleep(retry_delays[attempt - 1])
        try:
            resp = http_get(url, headers=headers, params=params, timeout_seconds=HTTP_TIMEOUT_SECONDS)
        except Exception as exc:
            last_error = safe_error(exc, 500)
            append_restart_attempt(payload, {
                "stage": "processInstanceInfo",
                "attempt": attempt + 1,
                "result": "http_exception",
                "error": last_error,
            })
            if attempt < max_attempts - 1:
                continue
            raise ReviewError("DINGTALK_YIDA_PROCESS_INSTANCE_HTTP_ERROR", "processInstanceInfo request failed: {}".format(last_error)) from exc

        if resp.status_code >= 400:
            last_error = "processInstanceInfo GET {} HTTP {}{}".format(url, resp.status_code, response_body_suffix(resp))
            append_restart_attempt(payload, {
                "stage": "processInstanceInfo",
                "attempt": attempt + 1,
                "statusCode": resp.status_code,
                "contentType": response_content_type(resp),
                "responsePreview": response_body_preview(resp),
            })
            if should_retry_source_instance_response(resp.status_code, response_body_preview(resp)) and attempt < max_attempts - 1:
                continue
            raise ReviewError("DINGTALK_YIDA_PROCESS_INSTANCE_HTTP_ERROR", last_error)

        try:
            data = resp.json()
        except json.JSONDecodeError as exc:
            append_restart_attempt(payload, {
                "stage": "processInstanceInfo",
                "attempt": attempt + 1,
                "statusCode": resp.status_code,
                "contentType": response_content_type(resp),
                "result": "non_json",
            })
            raise ReviewError(
                "DINGTALK_YIDA_PROCESS_INSTANCE_BAD_RESPONSE",
                "processInstanceInfo returned non-JSON response{}".format(response_content_type_suffix(resp)),
            ) from exc

        try:
            ensure_dingtalk_openapi_success(data, "processInstanceInfo")
        except ReviewError as exc:
            last_error = safe_error(exc, 500)
            append_restart_attempt(payload, {
                "stage": "processInstanceInfo",
                "attempt": attempt + 1,
                "statusCode": resp.status_code,
                "result": "api_error",
                "error": last_error,
            })
            if should_retry_source_instance_data(data) and attempt < max_attempts - 1:
                continue
            raise

        append_restart_attempt(payload, {
            "stage": "processInstanceInfo",
            "attempt": attempt + 1,
            "statusCode": resp.status_code,
            "result": "success",
        })
        return normalize_dingtalk_process_instance_response(data)

    raise ReviewError("DINGTALK_YIDA_PROCESS_INSTANCE_HTTP_ERROR", last_error or "processInstanceInfo failed")


def parse_retry_delays(value: str) -> List[float]:
    delays: List[float] = []
    for part in str(value or "").split(","):
        try:
            delay = float(part.strip())
        except (TypeError, ValueError):
            continue
        if 0 < delay <= 10:
            delays.append(delay)
    return delays


def should_retry_source_instance_response(status_code: int, preview: str) -> bool:
    if status_code >= 500:
        return True
    text = str(preview or "")
    return "数据不存在" in text or "not exist" in text.lower() or "not found" in text.lower()


def should_retry_source_instance_data(data: Dict[str, Any]) -> bool:
    text = json.dumps(data, ensure_ascii=False)
    code = str(data.get("code") or data.get("errcode") or data.get("errorCode") or "")
    return (
        code == "innerError"
        or "数据不存在" in text
        or "已删除" in text
        or "not exist" in text.lower()
        or "not found" in text.lower()
    )


def normalize_dingtalk_process_instance_response(data: Dict[str, Any]) -> Dict[str, Any]:
    if data.get("success") is True and "result" in data:
        return data
    return {
        "success": True,
        "result": {
            "data": data,
        },
    }


def fetch_dingtalk_yida_form_instance_by_id(payload: Dict[str, Any], form_instance_id: str) -> Dict[str, Any]:
    app_type = str(payload.get("appType") or APP_TYPE_DEFAULT)
    language = str(payload.get("language") or "zh_CN")
    user_id = first_non_empty([
        payload.get("userId"),
        payload.get("operateUserId"),
        payload.get("triggerUserId"),
        env_value("YIDA_USER_ID", ""),
    ])
    system_token = env_value("YIDA_SYSTEM_TOKEN", "")
    if not form_instance_id:
        raise ReviewError("PARAM_MISSING", "formInstanceId is required")
    if not user_id:
        raise ReviewError("PARAM_MISSING", "YIDA_USER_ID or triggerUserId is required")
    if not system_token:
        raise ReviewError("ENV_MISSING", "YIDA_SYSTEM_TOKEN is not configured")

    access_token = get_dingtalk_access_token()
    url = resolve_dingtalk_yida_form_instances_query_url()
    headers = {
        "Content-Type": "application/json",
        "x-acs-dingtalk-access-token": access_token,
    }
    candidates = source_form_uuid_candidates(payload)
    last_error = ""
    for form_uuid in candidates:
        body = {
            "appType": app_type,
            "systemToken": system_token,
            "userId": user_id,
            "language": language,
            "formUuid": form_uuid,
            "formInstanceIdList": [form_instance_id],
            "needFormInstanceValue": True,
        }
        append_restart_attempt(payload, {
            "stage": "formInstanceInfo",
            "method": "POST",
            "url": url,
            "formUuid": form_uuid,
            "requestShape": sorted(body.keys()),
        })
        resp = http_post(url, headers=headers, json_body=body, timeout_seconds=HTTP_TIMEOUT_SECONDS)
        if resp.status_code >= 400:
            last_error = "formInstanceInfo POST {} HTTP {}{}".format(url, resp.status_code, response_body_suffix(resp))
            append_restart_attempt(payload, {
                "stage": "formInstanceInfo",
                "formUuid": form_uuid,
                "statusCode": resp.status_code,
                "contentType": response_content_type(resp),
                "responsePreview": response_body_preview(resp),
            })
            continue
        try:
            data = resp.json()
        except json.JSONDecodeError as exc:
            last_error = "formInstanceInfo returned non-JSON response{}".format(response_content_type_suffix(resp))
            append_restart_attempt(payload, {
                "stage": "formInstanceInfo",
                "formUuid": form_uuid,
                "statusCode": resp.status_code,
                "contentType": response_content_type(resp),
                "result": "non_json",
            })
            continue
        try:
            ensure_dingtalk_openapi_success(data, "formInstanceInfo")
        except ReviewError as exc:
            last_error = safe_error(exc, 500)
            append_restart_attempt(payload, {
                "stage": "formInstanceInfo",
                "formUuid": form_uuid,
                "statusCode": resp.status_code,
                "result": "api_error",
                "error": last_error,
            })
            continue
        normalized = normalize_dingtalk_form_instance_response(data, form_uuid)
        if extract_source_form_data(normalized, FORM_SOURCE_FIELDS.get(form_uuid, {})):
            append_restart_attempt(payload, {
                "stage": "formInstanceInfo",
                "formUuid": form_uuid,
                "statusCode": resp.status_code,
                "result": "success",
            })
            payload["sourceFormUuid"] = form_uuid
            return normalized
        last_error = "formInstanceInfo returned no usable data for {}".format(form_uuid)
        append_restart_attempt(payload, {
            "stage": "formInstanceInfo",
            "formUuid": form_uuid,
            "statusCode": resp.status_code,
            "result": "empty",
        })
    raise ReviewError("DINGTALK_YIDA_FORM_INSTANCE_NOT_FOUND", last_error or "form instance not found")


def source_form_uuid_candidates(payload: Dict[str, Any]) -> List[str]:
    candidates: List[str] = []
    explicit = str(payload.get("sourceFormUuid") or payload.get("formUuid") or "").strip()
    if explicit:
        candidates.append(explicit)
    document_type = str(payload.get("documentType") or "")
    form_uuid = form_uuid_for_document_type(document_type)
    if form_uuid:
        candidates.append(form_uuid)
    candidates.extend(SUPPORTED_SOURCE_FORM_UUIDS)
    unique: List[str] = []
    for item in candidates:
        if item and item not in unique:
            unique.append(item)
    return unique


def normalize_dingtalk_form_instance_response(data: Dict[str, Any], form_uuid: str) -> Dict[str, Any]:
    rows = normalize_rows(data)
    row = rows[0] if rows and isinstance(rows[0], dict) else data
    form_data = parse_instance_value(row.get("instanceValue"))
    if not form_data:
        form_data = extract_source_form_data(row, FORM_SOURCE_FIELDS.get(form_uuid, {}))
    form_inst_id = first_non_empty([
        row.get("formInstanceId"),
        row.get("formInstId"),
        row.get("instanceId"),
    ])
    normalized = dict(row)
    if form_uuid and not normalized.get("formUuid"):
        normalized["formUuid"] = form_uuid
    if form_inst_id:
        normalized["formInstId"] = form_inst_id
        normalized["formInstanceId"] = form_inst_id
    if form_data:
        normalized["formData"] = form_data
        normalized["data"] = form_data
    return {
        "success": True,
        "result": {
            "data": normalized,
        },
    }


def parse_instance_value(value: Any) -> Dict[str, Any]:
    parsed = value
    if isinstance(value, str):
        parsed = try_parse_json(value)
    if isinstance(parsed, dict):
        return parsed
    return {}


def normalize_task_id_for_openapi(task_id: str) -> Any:
    try:
        return int(task_id)
    except (TypeError, ValueError):
        return task_id


def has_same_todo_task(records: List[Any], task_id: str, current_activity_id: str) -> bool:
    normalized_task_id = str(task_id or "")
    normalized_activity_id = str(current_activity_id or "")
    for record in records:
        if not isinstance(record, dict):
            continue
        record_type = str(record.get("type") or "").upper()
        action_ext = str(record.get("actionExt") or "").lower()
        if record_type != "TODO" and action_ext != "doing":
            continue
        if normalized_task_id and str(record.get("taskId") or "") == normalized_task_id:
            return True
        if normalized_activity_id and str(record.get("activityId") or "") == normalized_activity_id:
            return True
    return False


def has_return_operation_record(records: List[Any], task_id: str, current_activity_id: str) -> bool:
    normalized_task_id = str(task_id or "")
    normalized_activity_id = str(current_activity_id or "")
    for record in records:
        if not isinstance(record, dict):
            continue
        text = " ".join([
            str(record.get("showName") or ""),
            str(record.get("action") or ""),
            str(record.get("actionExt") or ""),
            str(record.get("remark") or ""),
        ])
        if "退回" not in text and "restart" not in text.lower():
            continue
        if normalized_task_id and str(record.get("taskId") or "") == normalized_task_id:
            return True
        if normalized_activity_id and str(record.get("activityId") or "") == normalized_activity_id:
            return True
        return True
    return False


def response_content_type_suffix(resp: Any) -> str:
    headers = getattr(resp, "headers", None)
    content_type = ""
    if isinstance(headers, dict):
        content_type = str(headers.get("content-type") or headers.get("Content-Type") or "")
    if not content_type:
        return ""
    return "; content-type={}".format(content_type[:80])


def ensure_dingtalk_openapi_success(data: Dict[str, Any], action: str) -> None:
    if data.get("success") is True or data.get("result") is True:
        return
    body = data.get("body")
    if isinstance(body, dict) and (body.get("success") is True or body.get("result") is True):
        return
    result = data.get("result")
    if isinstance(result, dict) and (result.get("success") is True or result.get("result") is True):
        return
    error_code = data.get("code") or data.get("errcode") or data.get("errorCode") or ""
    if data.get("success") is not False and str(error_code) in ("0", "") and data.get("errcode") in (0, "0", None):
        return
    error_msg = data.get("message") or data.get("errmsg") or data.get("errorMsg") or "{} failed".format(action)
    raise ReviewError("DINGTALK_YIDA_RESTART_FAILED", "{} {}".format(error_code, error_msg).strip())


def yida_post(app_type: str, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
    base_url = env_value("YIDA_BASE_URL", "https://lqm1bd.aliwork.com").rstrip("/")
    headers, body = build_yida_request_parts(base_url, params)

    resp = None
    last_error: Optional[Exception] = None
    for attempt in range(2):
        try:
            resp = http_post(base_url + path, headers=headers, form_data=body, timeout_seconds=HTTP_TIMEOUT_SECONDS)
            break
        except Exception as exc:
            last_error = exc
            if attempt == 0:
                time.sleep(1)
                continue
    if resp is None:
        raise ReviewError("YIDA_HTTP_ERROR", "Yida API request failed") from last_error
    if resp.status_code >= 400:
        raise ReviewError("YIDA_HTTP_ERROR", "Yida API HTTP {}".format(resp.status_code))
    try:
        return resp.json()
    except json.JSONDecodeError as exc:
        content_type = str(resp.headers.get("content-type") or "")
        raise ReviewError(
            "YIDA_BAD_RESPONSE",
            "Yida API returned non-JSON response; content-type={}".format(content_type[:80]),
        ) from exc


def yida_get(app_type: str, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
    base_url = env_value("YIDA_BASE_URL", "https://lqm1bd.aliwork.com").rstrip("/")
    headers, query = build_yida_request_parts(base_url, params)

    resp = None
    last_error: Optional[Exception] = None
    for attempt in range(2):
        try:
            resp = http_get(base_url + path, headers=headers, params=query, timeout_seconds=HTTP_TIMEOUT_SECONDS)
            break
        except Exception as exc:
            last_error = exc
            if attempt == 0:
                time.sleep(1)
                continue
    if resp is None:
        raise ReviewError("YIDA_HTTP_ERROR", "Yida API request failed") from last_error
    if resp.status_code >= 400:
        raise ReviewError("YIDA_HTTP_ERROR", "Yida API HTTP {}".format(resp.status_code))
    try:
        return resp.json()
    except json.JSONDecodeError as exc:
        content_type = str(resp.headers.get("content-type") or "")
        raise ReviewError(
            "YIDA_BAD_RESPONSE",
            "Yida API returned non-JSON response; content-type={}".format(content_type[:80]),
        ) from exc


def build_yida_request_parts(base_url: str, params: Dict[str, Any]) -> Tuple[Dict[str, str], Dict[str, Any]]:
    headers = {
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "Accept": "application/json, text/plain, */*",
        "Origin": base_url,
        "Referer": base_url + "/",
        "x-requested-with": "XMLHttpRequest",
    }
    body = dict(params)

    system_token = env_value("YIDA_SYSTEM_TOKEN", "")
    user_id = env_value("YIDA_USER_ID", "")
    cookie = env_value("YIDA_COOKIE", "")
    csrf = env_value("YIDA_CSRF_TOKEN", "")
    if cookie:
        headers["Cookie"] = cookie
        if csrf:
            headers["global_csrf_token"] = csrf
        body["_api"] = "nattyFetch"
        body["_mock"] = "false"
        body["_stamp"] = str(int(time.time() * 1000))
        if csrf:
            body["_csrf_token"] = csrf
    elif system_token:
        body["systemToken"] = system_token
        if user_id:
            body["userId"] = user_id

    if not system_token and not cookie:
        raise ReviewError("YIDA_CREDENTIALS_MISSING", "Yida write credentials are not configured")
    return headers, body


def ensure_yida_success(data: Dict[str, Any], action: str) -> None:
    success = data.get("success") is True
    error_code = data.get("errorCode")
    if success and error_code in (None, "", 0, "0"):
        return
    error_msg = data.get("errorMsg") or data.get("message") or data.get("msg") or data.get("throwable") or ""
    detail = " ".join([str(item) for item in (error_code, error_msg) if str(item or "").strip()])
    if detail:
        raise ReviewError("YIDA_WRITE_FAILED", "{} failed: {}".format(action, detail[:160]))
    raise ReviewError("YIDA_WRITE_FAILED", "{} failed".format(action))


def get_http_session():
    global SESSION
    if SESSION is not None:
        return SESSION
    try:
        import requests
    except Exception as exc:
        raise ReviewError("DEPENDENCY_MISSING", "Python dependency requests is not installed") from exc
    SESSION = requests.Session()
    return SESSION


def http_post(
    url: str,
    headers: Optional[Dict[str, str]] = None,
    json_body: Optional[Dict[str, Any]] = None,
    form_data: Optional[Dict[str, Any]] = None,
    timeout_seconds: int = HTTP_TIMEOUT_SECONDS,
):
    return http_request("POST", url, headers=headers, json_body=json_body, form_data=form_data, timeout_seconds=timeout_seconds)


def http_request(
    method: str,
    url: str,
    headers: Optional[Dict[str, str]] = None,
    json_body: Optional[Dict[str, Any]] = None,
    form_data: Optional[Dict[str, Any]] = None,
    timeout_seconds: int = HTTP_TIMEOUT_SECONDS,
):
    session = get_http_session()
    method_name = str(method or "POST").strip().lower()
    if json_body is not None:
        return getattr(session, method_name)(url, headers=headers, json=json_body, timeout=timeout_seconds)
    return getattr(session, method_name)(url, headers=headers, data=form_data, timeout=timeout_seconds)


def http_get(
    url: str,
    headers: Optional[Dict[str, str]] = None,
    params: Optional[Dict[str, Any]] = None,
    timeout_seconds: int = HTTP_TIMEOUT_SECONDS,
):
    session = get_http_session()
    return session.get(url, headers=headers, params=params, timeout=timeout_seconds)


def extract_record_id(data: Dict[str, Any]) -> str:
    candidates: List[Any] = [
        data.get("formInstId"),
        data.get("data"),
        data.get("result"),
    ]
    content = data.get("content")
    if isinstance(content, dict):
        candidates.extend([
            content.get("formInstId"),
            content.get("instanceId"),
            content.get("id"),
            content.get("serialNo"),
            content.get("documentNo"),
        ])
    for item in candidates:
        if isinstance(item, str) and item:
            return item
        if isinstance(item, list):
            for child in item:
                if isinstance(child, str) and child:
                    return child
                if isinstance(child, dict):
                    nested = extract_record_id(child)
                    if nested:
                        return nested
        if isinstance(item, dict):
            nested = extract_record_id(item)
            if nested:
                return nested
    return ""


def current_time_ms() -> int:
    return int(datetime.now(tz=timezone.utc).timestamp() * 1000)


def to_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def required_env(name: str) -> str:
    value = env_value(name, "")
    if not value:
        raise ReviewError("ENV_MISSING", "{} is not configured".format(name))
    return value


def env_value(name: str, default: str) -> str:
    return str(os.environ.get(name) or default).strip()


def env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return str(raw).strip().lower() not in ("0", "false", "no", "off", "否")


def truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in ("1", "true", "yes", "on", "y")


def log_status(context, request_id: str, status: str, code: str, detail: Optional[Dict[str, Any]] = None) -> None:
    body = {
        "requestId": request_id or "unknown",
        "status": status,
        "code": code,
        "codeVersion": CODE_VERSION,
    }
    if isinstance(detail, dict):
        body.update(safe_log_detail(detail))
    message = json.dumps(body, ensure_ascii=False)
    try:
        if status == "failed":
            context.error(message)
        else:
            context.log(message)
    except Exception:
        pass


def safe_error(err: Exception, max_length: int = 200) -> str:
    text = str(err) or err.__class__.__name__
    return redact_sensitive_text(text)[:max_length]
