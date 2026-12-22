"""Authoritative review sources: title, rich-text body, uploaded file titles.

This module has no network or model dependencies. It never reads payload aliases,
company/type/number as authored evidence, nor AI summaries or previous findings.
"""
import hashlib
import html
import json
import re

VERSION = "authored-sources-v1"
POLICY = (
    "审查原文严格限定为用户填写的公文标题、富文本正文、上传附件标题。"
    "文种仅用于选择适用规则，不是待修改原文。公司主体、文号、固定抬头、"
    "表单标签、AI摘要、历史意见和程序生成的结构标记均不得作为原文证据。"
    "每项问题须引用这三类来源内真实存在的原文；location只填写公文标题、"
    "正文位置或上传附件标题，不得猜测页面抬头位置。附件仅审查标题，不审查附件内容。"
)


def compact_with_offsets(value):
    text = html.unescape(str(value or ""))
    chars, offsets = [], []
    quotes = {"“": '"', "”": '"', "‘": "'", "’": "'"}
    for i, ch in enumerate(text):
        if not ch.isspace() and ch not in "\u200b\u200c\u200d\ufeff":
            chars.append(quotes.get(ch, ch))
            offsets.append(i)
    return "".join(chars), offsets, text


def snapshot(payload, plain_text, attachment_titles, structure, field_map=None):
    fields = field_map or {}
    title = str(payload.get("documentTitle") or "")
    raw_body = payload.get("bodyText")
    rich = payload.get("_bodyRichText")
    # The normalized body may itself contain literal markup-like characters.
    # If it was extracted from the current rich text, do not parse it again.
    rich_body = plain_text(rich) if rich is not None else None
    body = rich_body if rich_body is not None and raw_body == rich_body else plain_text(raw_body)
    records = [
        {"sourceId": "title", "kind": "title", "fieldId": fields.get("documentTitle", "documentTitle"), "text": title},
        {"sourceId": "body", "kind": "body", "fieldId": fields.get("bodyRichText", "bodyText"), "text": body},
    ]
    for i, name in enumerate(attachment_titles, 1):
        records.append({"sourceId": "attachment:{}".format(i), "kind": "attachment",
                        "fieldId": fields.get("attachments", "attachmentTitles"), "text": str(name)})
    # Coordinates are taken from actual editor nodes, not from model prose.
    cells = []
    for block in structure.get("blocks", []):
        if block.get("type") == "table":
            for cell in block.get("cells", []):
                cells.append({k: cell.get(k) for k in ("text", "sourcePath", "row", "column")})
                cells[-1]["tableId"] = block.get("tableId")
    identity = {k: str(payload.get(k) or "") for k in ("sourceFormUuid", "sourceFormInstId", "processInstanceId")}
    serialized = json.dumps({"version": VERSION, "identity": identity,
                             "documentType": str(payload.get("documentType") or ""),
                             "records": records, "cells": cells,
                             "attachmentReadState": payload.get("_attachmentFieldReadState", ""),
                             "complete": structure.get("complete", True)},
                            ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {"version": VERSION, "sha256": hashlib.sha256(serialized.encode()).hexdigest(),
            "records": records, "cells": cells, "complete": structure.get("complete", True)}


def locate(snap, detail, strict=False):
    snippet = str(detail.get("originalSnippet") or "").strip()
    # Punctuation evidence must preserve glyph/direction/spacing exactly.
    compact = (lambda value: (str(value or ""), list(range(len(str(value or "")))), str(value or ""))) if strict else compact_with_offsets
    needle, _, _ = compact(snippet)
    if not needle:
        return [], "missing_original_snippet"
    location = str(detail.get("location") or "")
    if re.search(r"标题上方|固定抬头|表单抬头|页面抬头|系统字段|表单标签|AI摘要|历史审查", location, re.I):
        return [], "non_authored_location"
    source_ref = detail.get("sourceRef")
    source_id = str(source_ref.get("sourceId") or "") if isinstance(source_ref, dict) else ""
    allowed_kind = ""
    if "正文" in location or "段落" in location or "表格" in location or "chunk" in location.lower():
        allowed_kind = "body"
    elif "附件" in location:
        allowed_kind = "attachment"
    elif "标题" in location or "title" in location.lower():
        allowed_kind = "title"
    matches = []
    for record in snap["records"]:
        if source_id and record["sourceId"] != source_id:
            continue
        if allowed_kind and record["kind"] != allowed_kind:
            continue
        value, offsets, decoded = compact(record["text"])
        start = value.find(needle)
        while start >= 0 and len(matches) < 32:
            first, last = offsets[start], offsets[start + len(needle) - 1] + 1
            ref = {k: record[k] for k in ("sourceId", "kind", "fieldId")}
            ref.update({"start": first, "end": last, "snapshotSha256": snap["sha256"]})
            if record["kind"] == "title":
                ref["location"] = "公文标题"
            elif record["kind"] == "attachment":
                ref["location"] = "上传附件标题第{}项".format(record["sourceId"].split(":")[1])
            else:
                ref["location"] = "正文第{}行".format(decoded[:first].count("\n") + 1)
                matching_cells = [cell for cell in snap["cells"] if needle in compact(cell.get("text"))[0]]
                if len(matching_cells) == 1 and value.count(needle) == 1:
                    cell = matching_cells[0]
                    ref["sourcePath"] = cell.get("sourcePath")
                    ref["location"] = "正文表格{}第{}行第{}列".format(cell.get("tableId"), cell.get("row"), cell.get("column"))
            matches.append(ref)
            start = value.find(needle, start + 1)
    if not matches:
        return [], "original_snippet_not_in_allowed_source"
    if not source_id and not allowed_kind and len({m["kind"] for m in matches}) > 1:
        return [], "ambiguous_source_kind"
    return matches, ""


def bind_location(detail, matches):
    revised = dict(detail)
    revised["sourceRef"] = {k: v for k, v in matches[0].items() if k != "location"}
    revised["location"] = "、".join(dict.fromkeys(m["location"] for m in matches[:3]))[:40]
    return revised
