"""Authored-body F2 evidence and source-bound summary validation. No I/O."""
import json
import calendar
import re
import unicodedata

VERSION = 'document-quality-v180'
APPROVAL = re.compile(r'(?:批准|审批|审核|审定|审签|拟制|拟稿|起草|编制|复核|签发)(?:人)?\s*[:：]')
SIGNING = re.compile(r'^(?:落款|署名|发文单位|发文部门|成文日期|签署人|签署日期)\s*[:：]?\s*')
BUSINESS = re.compile(r'责任部门|责任人|负责人|联系人|经办人|牵头部门|完成时间|工作任务|值班|名单|签到')
APPENDIX = re.compile(r'^附件\s*(?:[：:]|[一二三四五六七八九十\d]+(?:[：:]|$))')
# Permit layout whitespace around date units/separators, never inside digits or
# across paragraph/table-cell line boundaries. NFKC handles full-width spaces.
DATE_SPACE = r'[^\S\r\n\v\f\x85\u2028\u2029]*'
DATE = re.compile(r'(?<!\d)(?:(\d{4})'+DATE_SPACE+r'年'+DATE_SPACE+r')?(\d{1,3})'+DATE_SPACE+r'月(?:'+DATE_SPACE+r'(\d{1,2})'+DATE_SPACE+r'[日号])?')
ISO_DATE = re.compile(r'(?<!\d)(\d{4})'+DATE_SPACE+r'[-/.]'+DATE_SPACE+r'(\d{1,2})'+DATE_SPACE+r'[-/.]'+DATE_SPACE+r'(\d{1,2})(?!\d)')
FAILED_SUMMARY = '摘要生成失败，请重新生成。'


def compact(text):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', str(text or '')))


def approval_line(text, is_signature):
    """Explicit label/value fields, never narrative mentions of approval."""
    text = str(text or '').strip()
    matches = list(APPROVAL.finditer(text))
    if not matches or matches[0].start() != 0:
        return False
    for i, match in enumerate(matches):
        value = text[match.end():matches[i+1].start() if i+1 < len(matches) else len(text)]
        names = [x.strip() for x in re.split(r'[、,，;；/\s]+', value) if x.strip()]
        if not names or not all(is_signature(name) for name in names):
            return False
    return True


def body_f2_evidence(structure, title, is_signature, is_date):
    """Inspect actual paragraphs/cells, preserving each distinct source location."""
    blocks = structure.get('contentBlocks', [])
    complete = structure.get('structureComplete', False)
    titles, signatures = [], []
    target = compact(title)
    used = set()

    def evidence(block, text, cell=None):
        if cell:
            location = '正文表格{}第{}行第{}列'.format(block['tableId'], cell['row'], cell['column'])
        else:
            location = '正文内容块{}'.format(block['blockId'])
        return {'text': text, 'location': location, 'sourcePath': (cell or block)['sourcePath']}

    for i, block in enumerate(blocks):
        if block['type'] == 'table':
            for cell in block.get('cells', []):
                if target and compact(cell['text']) == target:
                    titles.append(evidence(block, cell['text'], cell))
            continue
        if i in used or not target:
            continue
        for count in range(1, 4):
            group = blocks[i:i+count]
            if len(group) != count or any(b['type'] != 'paragraph' for b in group):
                break
            value = '\n'.join(b['text'] for b in group)
            normalized = compact(re.sub(r'^(?:公文标题|标题)\s*[:：]\s*', '', value))
            if normalized == target:
                titles.append(evidence(block, value))
                used.update(range(i, i+count))
                break
            if len(normalized) >= len(target):
                break

    if not complete:
        return {'titles': titles, 'signatures': [], 'complete': False}

    used = set()
    for i, block in enumerate(blocks):
        if block['type'] == 'table':
            cells = block.get('cells', [])
            if block.get('role') == 'business' or not block.get('complete'):
                continue
            # Labels and values may occupy adjacent cells; preserve row evidence.
            for row in sorted({c['row'] for c in cells}):
                group = [c for c in cells if c['row'] == row and c['text'].strip()]
                text = ' '.join(c['text'] for c in group)
                if group and approval_line(text, is_signature):
                    signatures.append(evidence(block, text, group[0]))
            continue
        text = block['text'].strip()
        if approval_line(text, is_signature):
            signatures.append(evidence(block, text))
            continue
        if i in used or not is_signature(SIGNING.sub('', text).strip()):
            continue
        group = []
        for j in range(i, min(i+6, len(blocks))):
            b = blocks[j]
            if b['type'] != 'paragraph' or not is_signature(SIGNING.sub('', b['text']).strip()):
                break
            group.append(b)
        values = [SIGNING.sub('', b['text']).strip() for b in group]
        before = blocks[i-1]['text'] if i else ''
        after = blocks[i+len(group)]['text'] if i+len(group) < len(blocks) else ''
        explicit = any(SIGNING.match(b['text']) for b in group)
        boundary = (not after or bool(APPENDIX.match(after))
                    or approval_line(after, is_signature)
                    or bool(re.search(r'特此(?:通报|通知|报告)|请.*(?:批示|审批)', before)))
        pair = any(is_date(v) for v in values) and any(not is_date(v) for v in values)
        if group and (explicit or (pair and boundary)) and not BUSINESS.search(before):
            signatures.append(evidence(block, '\n'.join(b['text'] for b in group)))
            used.update(range(i, i+len(group)))
    return {'titles': titles, 'signatures': signatures, 'complete': True}


def extract_summary(text):
    """Read complete JSON summaries without requiring review-detail fields.

    Accept a JSON fence and complete streaming snapshots; trailing prose may
    follow a complete object, but a truncated later JSON snapshot fails closed.
    No text repair, inferred dates or plaintext-to-summary conversion occurs.
    """
    value = str(text or '').lstrip('\ufeff').strip()
    fenced = re.fullmatch(r'```(?:json)?\s*\n([\s\S]*?)\n```', value, re.I)
    if fenced:
        value = fenced.group(1).strip()
    if not value.startswith('{'):
        return ''
    decoder = json.JSONDecoder(strict=False)
    position = 0
    summary = ''
    while position < len(value):
        while position < len(value) and value[position].isspace():
            position += 1
        if position == len(value):
            break
        if value[position] not in '{[':
            break
        try:
            obj, position = decoder.raw_decode(value, position)
        except json.JSONDecodeError:
            return ''
        if not isinstance(obj, dict) or not isinstance(obj.get('documentSummary'), str):
            return ''
        summary = obj['documentSummary']
    return summary


def date_facts(text):
    text = unicodedata.normalize('NFKC', str(text or ''))
    facts = []
    for regex in (DATE, ISO_DATE):
        for m in regex.finditer(text):
            y, mo, day = (int(v) if v else None for v in m.groups())
            valid = bool(1 <= mo <= 12)
            if day is not None and valid:
                valid = 1 <= day <= calendar.monthrange(y or 2000, mo)[1]
            facts.append({'year': y, 'month': mo, 'day': day, 'valid': valid})
    return facts


def same_period(a, b):
    return a['month'] == b['month'] and (not a['year'] or not b['year'] or a['year'] == b['year'])


def validate_summary(summary, title, body, main_body=''):
    if not str(summary or '').strip() or summary == FAILED_SUMMARY:
        return ['empty_summary']
    source = date_facts(str(title or '')+'\n'+str(body or ''))
    output = date_facts(summary)
    if any(not d['valid'] for d in output):
        return ['invalid_summary_date']
    for d in output:
        if not any(s['valid'] and same_period(d, s) and (d['day'] is None or d['day'] == s['day']) for s in source):
            return ['unsupported_summary_date']
    # A monthly document must retain its subject period. Signing/publication
    # dates are independently valid facts, never replacements for that period.
    topics = [d for d in date_facts(title) if d['valid'] and d['day'] is None]
    if len(topics) == 1:
        topic = topics[0]
        # A concrete deadline/signing date in another month is not a competing
        # monthly subject period (e.g. September report due October 12).
        main = [d for d in date_facts(main_body) if d['day'] is None]
        if main and not any(same_period(topic, d) for d in main):
            return ['source_period_conflict']
        if not any(same_period(topic, d) for d in output):
            return ['subject_period_missing']
    return []
