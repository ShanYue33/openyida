"""Group verified findings for presentation, retaining each source occurrence.

This module never decides whether an issue exists. Detection and source checks
run on atomic findings before this projection; history is expanded before its
existing occurrence-level resolution checks.
"""
import copy
import re
import punctuation_review

VERSION = 'issue-grouping-v2-history-presentation'
FIELDS = ('issueTitle', 'riskLevel', 'rule', 'location', 'originalSnippet',
          'description', 'suggestion', 'handleType')
TITLE_COUNT = re.compile(r'（([2-9]|[1-9]\d+)处）$')


def base_title(value):
    return TITLE_COUNT.sub('', str(value or ''))


def key(detail):
    # Matching the entire explanation/action prevents merging unrelated F2 or
    # K4 defects and different corrections merely because titles are alike.
    values = [str(detail.get(k) or '').strip() for k in
              ('rule', 'issueTitle', 'riskLevel', 'description', 'suggestion', 'handleType')]
    values[1] = base_title(values[1])
    return tuple(values) if all(values) else None


def atoms(details):
    result = []
    for detail in details:
        if not isinstance(detail, dict):
            continue
        children = detail.get('_groupOccurrences')
        result.extend(copy.deepcopy(children if isinstance(children, list) else [detail]))
    return result


def group_details(details):
    buckets, order = {}, []
    for index, detail in enumerate(atoms(details)):
        group_key = key(detail) or ('ungrouped', index)
        if group_key not in buckets:
            buckets[group_key] = []
            order.append(group_key)
        group = buckets[group_key]
        identity = (detail.get('location'), detail.get('originalSnippet'))
        if not any((x.get('location'), x.get('originalSnippet')) == identity for x in group):
            group.append(detail)
    output = []
    for group_key in order:
        group = buckets[group_key]
        item = copy.deepcopy(group[0])
        item['issueTitle'] = base_title(item.get('issueTitle'))
        if len(group) > 1:
            item['issueTitle'] += '（{}处）'.format(len(group))
            item['location'] = '\n'.join('[{}] {}'.format(i+1, d.get('location', '')) for i, d in enumerate(group))
            item['originalSnippet'] = '\n'.join('[{}] {}'.format(i+1, d.get('originalSnippet', '')) for i, d in enumerate(group))
            item['_groupOccurrences'] = group
            # No single sourceRef can represent the entire group.
            item.pop('sourceRef', None)
        output.append(item)
    return output


def displayed_quote(detail, normalize):
    return str(detail.get('originalSnippet') or '') if detail.get('_groupOccurrences') else normalize(detail.get('originalSnippet', ''))


def current_history_rows(rows, fields, value=str):
    """Project already verified current atoms without changing pilot statuses.

    History matching must happen before this call. Use the same grouping key as
    apply_issue_group_presentation, not the legacy history display aliases.
    """
    details = [{k:value(r.get(fields.get('detail'+k[0].upper()+k[1:], '')) or '')
                for k in FIELDS} for r in rows if isinstance(r, dict)]
    output = []
    for detail in group_details(details):
        row = {fields['detail'+k[0].upper()+k[1:]]:detail.get(k, '') for k in FIELDS
               if fields.get('detail'+k[0].upper()+k[1:])}
        if fields.get('detailResolved'):
            row[fields['detailResolved']] = '本轮检出'
        output.append(row)
    return output


def _parts(text, count):
    matches = list(re.finditer(r'(?m)^\[(\d+)\] ', str(text or '')))
    if [int(m.group(1)) for m in matches] != list(range(1, count+1)) or not matches or matches[0].start() != 0:
        return None
    return [str(text)[m.end():matches[i+1].start() if i+1<len(matches) else len(str(text))].rstrip('\n') for i, m in enumerate(matches)]


def expand_rows(rows, fields, value=str):
    result = []
    for row in rows:
        if not isinstance(row, dict):
            result.append(row)
            continue
        title = value(row.get(fields.get('detailIssueTitle', '')) or '')
        match = TITLE_COUNT.search(title)
        count = int(match.group(1)) if match else 0
        locations = _parts(value(row.get(fields.get('detailLocation', '')) or ''), count) if count else None
        quotes = _parts(value(row.get(fields.get('detailOriginalSnippet', '')) or ''), count) if count else None
        if not locations or not quotes:
            result.append(dict(row))
            continue
        for location, quote in zip(locations, quotes):
            atom = dict(row)
            atom[fields['detailIssueTitle']] = base_title(title)
            atom[fields['detailLocation']] = location
            atom[fields['detailOriginalSnippet']] = quote
            result.append(atom)
    return result


def group_rows(rows, fields, value=str, active_only=True):
    buckets, order = {}, []
    for index, row in enumerate(expand_rows(rows, fields, value)):
        if not isinstance(row, dict):
            group_key = ('raw', index)
        else:
            detail = {k:value(row.get(fields.get('detail'+k[0].upper()+k[1:], '')) or '') for k in FIELDS}
            alias = repeated_punctuation_alias(detail) if active_only else None
            if alias:
                row = dict(row)
                for name in ('issueTitle', 'rule', 'description', 'suggestion'):
                    detail[name] = alias[name]
                    row[fields['detail'+name[0].upper()+name[1:]]] = alias[name]
            group_key = key(detail) or ('ungrouped', index)
        if group_key not in buckets:
            buckets[group_key] = []
            order.append(group_key)
        buckets[group_key].append(row)
    output = []
    resolved = fields.get('detailResolved')
    for group_key in order:
        group = buckets[group_key]
        if not isinstance(group[0], dict):
            output.extend(group)
            continue
        # Current remaining occurrences replace solved fragments of that same
        # issue in the approval-facing view. Other issue types retain history.
        active = [r for r in group if resolved and value(r.get(resolved) or '') != '是']
        selected = (active or group) if active_only else group
        details = [{k:value(r.get(fields.get('detail'+k[0].upper()+k[1:], '')) or '') for k in FIELDS} for r in selected]
        if not active and active_only:
            # A moved historical line is one piece of evidence. Preserve all
            # past coordinates but do not repeat its quote in the latest view.
            unique = []
            for detail in details:
                quote = detail.get('originalSnippet', '')
                old = next((x for x in unique if quote and x['originalSnippet'] and
                            (quote in x['originalSnippet'] or x['originalSnippet'] in quote)), None)
                if old is None:
                    unique.append(detail)
                else:
                    locations = old['location'].split('、') + detail['location'].split('、')
                    old['location'] = '、'.join(dict.fromkeys(locations))
                    if len(quote) > len(old['originalSnippet']):old['originalSnippet'] = quote
            details = unique
        grouped = group_details(details)
        for detail in grouped:
            row = dict(selected[0])
            for k in FIELDS:
                field = fields.get('detail'+k[0].upper()+k[1:])
                if field:
                    row[field] = detail.get(k, '')
            if resolved:
                row[resolved] = '否' if active else '是'
            output.append(row)
    return output


def health():
    d=dict(issueTitle='正文存在手工落款', rule='F2', riskLevel='红色风险',
           description='正文存在审批落款。', suggestion='删除审批落款。', handleType='修改后再提交',
           location='B4', originalSnippet='批准：张三')
    grouped=group_details([d, dict(d, location='B5', originalSnippet='审核：李四')])
    return {'version':VERSION, 'groupedCounts':True, 'occurrencesPreserved':True,
            'selfTestPassed':len(grouped)==1 and len(atoms(grouped))==2}


def row_key(row, fields, value=str):
    return key({k:value(row.get(fields.get('detail'+k[0].upper()+k[1:], '')) or '') for k in FIELDS})


def repeated_punctuation_alias(detail):
    """Recognize only an explicit repeated-mark claim with the marks quoted.

    Other W5 defects, different corrections and mixed defects stay independent.
    This is a display alias for a verified pattern, never a new review finding.
    """
    title = str(detail.get('issueTitle') or '')
    claim = title + ' ' + str(detail.get('description') or '')
    if not re.search(r'标点|符号|[句逗顿分冒]号', title) or not re.search(r'重复|连续|多余', claim):return None
    if re.search(r'错别字|漏字|主体|金额|日期|时间|落款|同时|另外', claim):return None
    quote = str(detail.get('originalSnippet') or '')
    matches = {(quote[a:b], fix) for a,b,kind,fix in punctuation_review.scan_text(quote, pairs=False) if kind=='repeat'}
    if len(matches)!=1:return None
    wrong, fix = next(iter(matches))
    return dict(detail,issueTitle='标点符号重复',rule='K4 标点与文字表述规范',
                description='同一位置连续重复了点号。',suggestion='将“'+wrong+'”改为“'+fix+'”。')


def covered_punctuation_duplicate(detail, canonical):
    alias = repeated_punctuation_alias(detail)
    if not alias:return False
    quote = str(detail.get('originalSnippet') or '')
    for other in canonical:
        text = str(other.get('originalSnippet') or '')
        if (other.get('issueTitle')=='标点符号重复' and alias['suggestion']==other.get('suggestion')
                and punctuation_review.source_kind(detail.get('location'))==punctuation_review.source_kind(other.get('location'))
                and quote and text and (quote in text or text in quote)):
            return True
    return False
