"""Deterministic punctuation checks over authored source records only.

All emitted findings are yellow/manual-confirmation. Coordinates refer to
decoded authored text, never template labels or generated structure markers.
"""
import re
from document_structure import aligned_units

VERSION = 'punctuation-v4-no-paired-symbol-check'
PUNCT_TITLE = re.compile(r'标点|分隔符|重复[的]*[逗句顿分冒]?号|[逗句顿分冒]号|括号|引号|书名号|成对符号|重复符号')
TIME = re.compile(r'(?<![0-9A-Za-z_.])([01]?\d|2[0-3])([；;，,、：:]{1,3})([0-5]\d)(?![\d.])')
TIME_BEFORE = re.compile(r'(?:上午|下午|凌晨|早上|晚上|中午|傍晚|时间|时刻|定于|于|从|至|到)\s*$')
TIME_AFTER = re.compile(r'^\s*(?:分|起飞|抵达|到达|出发|开会|召开|开始|结束|会议|航班|发车|登机|举行|截止)')
REPEATED = re.compile(r'([，。、；：])\1+|([,;:])\2+')
ASCII_PERIOD_AFTER_CLOSE = re.compile(r'(?<=[）】])\.(?=[\u4e00-\u9fff])')
PAIR_CLAIM = re.compile(r'成对符号|'
                        r'(?:符号|括号|引号|书名号|方括号|双引号|单引号).{0,4}'
                        r'(?:不成对|未成对|不配对|未配对|不匹配|未匹配|配对错误|未闭合|闭合错误|方向错误|不全)|'
                        r'(?:括号|引号|书名号)(?:缺失|缺少)|'
                        r'(?:左|右)(?:侧)?(?:括号|引号|书名号).{0,4}(?:缺失|缺少|未闭合)|'
                        r'(?:缺少|补齐|补全).{0,8}(?:左|右)?(?:括号|引号|书名号)')


def is_pair_claim(detail):
    """Recognize a model claim about symbol pairing, irrespective of its rule label.

    Historical rows remain readable through is_detail; only new claims are
    excluded by the review pipeline.
    """
    narrative = ' '.join(str(detail.get(k) or '') for k in
                         ('issueTitle', 'description', 'suggestion'))
    rules = set(re.findall(r'(?<![A-Z0-9])[A-Z]\d+(?!\d)', str(detail.get('rule', '')).upper()))
    # Preserve a real F1 document-type decision even if its explanation also
    # mentions punctuation. The pair-check retirement must not hide that risk.
    if rules == {'F1'} and re.search(
            r'事前|事后|事项已经完成|应改用|应使用|不应以|文种不适用|不宜使用|应当采用', narrative):
        return False
    return bool(PAIR_CLAIM.search(narrative))


def pair_only(detail):
    """Leave mixed claims for the existing atomic evidence review."""
    claim = ' '.join(str(detail.get(k) or '') for k in ('issueTitle','description','suggestion'))
    return is_pair_claim(detail) and not re.search(
        r'错别字|漏字|多字|重复字|重复词|断句|金额|年份|名称错误|逗号|分号|句号|顿号|冒号', claim)


def is_detail(detail):
    rules = set(re.findall(r'(?<![A-Z0-9])[A-Z]\d+(?!\d)', str(detail.get('rule','')).upper()))
    return bool(rules and rules <= {'K1','K4','F4'} and PUNCT_TITLE.search(
        str(detail.get('issueTitle',''))+' '+str(detail.get('description',''))))


def source_kind(location):
    value = str(location or '')
    if '附件' in value:
        match = re.search(r'附件标题第\d+项', value)
        return match.group(0) if match else '附件'
    if '标题' in value:
        return '标题'
    return '正文'


def detail_key(detail, location=True):
    """Keep punctuation and distinct locations; never collapse by K4 alone."""
    keys = ('rule','issueTitle','originalSnippet')
    key = tuple(str(detail.get(k) or '').strip() for k in keys)
    return key + ((str(detail.get('location') or '').strip() if location else source_kind(detail.get('location'))),)


def protected_ranges(text):
    patterns = [r'```[\s\S]*?```', r'`[^`\n]+`',
                r'https?://[^\s<>“”‘’（）【】《》，。；！？、\u4e00-\u9fff]+',
                r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}', r'[A-Za-z]:\\[^\s<>“”‘’（）【】《》，。；！？、]+',
                r'(?:型号|编号|序号|代码|版本)[：: ]*[A-Za-z0-9][A-Za-z0-9_.:：;；/-]*',
                r'[\[(]\s*-?\d+(?:\.\d+)?\s*[,，]\s*-?\d+(?:\.\d+)?\s*[\])]',
                r'“[，。、；：,;:!！?？.\s]+”', r'"[，。、；：,;:!！?？.\s]+"']
    ranges=[]
    for pattern in patterns:
        for m in re.finditer(pattern,text):
            end=m.end()
            if m.group().startswith(('http://','https://')):
                value=m.group()
                while value.endswith((')',']')) and value.count(value[-1])>value.count('(' if value[-1]==')' else '['):
                    value=value[:-1];end-=1
            ranges.append((m.start(),end))
    return ranges


def scan_text(text, pairs=True):
    """Scan active punctuation checks. `pairs` is kept for older callers."""
    protected = protected_ranges(text)
    def ignored(start,end):return any(start < b and end > a for a,b in protected)
    found=[]
    for m in TIME.finditer(text):
        if m.group(2) in (':','：') or ignored(*m.span()):continue
        before=text[max(0,m.start()-20):m.start()]
        after=text[m.end():m.end()+20]
        if not (TIME_BEFORE.search(before) or TIME_AFTER.search(after)):continue
        if re.search(r'(?:型号|编号|序号|代码|版本|比例|数量)[：: ]*$',before):continue
        found.append((m.start(),m.end(),'time',m.group(1)+':'+m.group(3)))
    for m in REPEATED.finditer(text):
        if ignored(*m.span()) or any(m.start()<b and m.end()>a for a,b,_,_ in found):continue
        # ASCII delimiters in machine data/CSV/code are not Chinese punctuation.
        if m.group(2) and not re.search(r'[\u4e00-\u9fff]',text[max(0,m.start()-12):m.end()+12]):continue
        found.append((m.start(),m.end(),'repeat',m.group(0)[0]))
    for m in ASCII_PERIOD_AFTER_CLOSE.finditer(text):
        if ignored(*m.span()) or any(m.start()<b and m.end()>a for a,b,_,_ in found):continue
        found.append((m.start(),m.end(),'ascii_period','。'))
    return sorted(found)


def segments(snap,structure):
    """Pair paragraphs across the whole body; never pair separate table cells."""
    for record in snap['records']:
        text=record['text']
        if record['kind']!='body' or not structure.get('tableCount'):
            yield record,0,text,record['kind']!='body' or structure.get('complete',True),''
            continue
        units,complete=aligned_units(dict(snap,records=[record]),structure)
        mapped=[(start,start+len(value),label) for _,start,value,label in units if label]
        if not complete:
            # Incomplete structure cannot establish pairing across cells.
            yield record,0,text,False,''
            continue
        cursor=0
        for start,end,label in mapped:
            if start>cursor:yield record,cursor,text[cursor:start],True,''
            yield record,start,text[start:end],True,label
            cursor=end
        if cursor<len(text):yield record,cursor,text[cursor:],True,''


def findings(snap,structure):
    details=[]
    for record,base,text,pairs,label in segments(snap,structure):
        for start,end,kind,fix in scan_text(text,pairs):
            start+=base;end+=base
            authored=record['text']
            # At most 60 characters, centred on the erroneous symbols.
            line_start=authored.rfind('\n',base,start)+1
            line_end=authored.find('\n',end,base+len(text))
            if line_end<0:line_end=base+len(text)
            left=max(base,line_start,start-18);right=min(line_end,end+18,left+60)
            snippet=authored[left:right]
            if record['kind']=='title':location='公文标题'
            elif record['kind']=='attachment':location='上传附件标题第'+record['sourceId'].split(':')[1]+'项'
            else:location=label or '正文第{}行'.format(authored[:start].count('\n')+1)
            column=start-(base if label else authored.rfind('\n',0,start)+1)+1
            location+='第{}字'.format(column)
            issue={'time':'时间分隔符误用','repeat':'标点符号重复',
                   'ascii_period':'中英文句号混用'}[kind]
            description={'time':'时刻中的小时和分钟之间误用了分隔符。',
                         'repeat':'同一位置连续重复了点号。',
                         'ascii_period':'中文语段的右括号后误用英文句点。'}[kind]
            suggestion='将“'+authored[start:end]+'”改为“'+fix+'”。'
            ref={k:record[k] for k in ('sourceId','kind','fieldId')}
            ref.update(start=start,end=end,snapshotSha256=snap['sha256'])
            details.append({'issueTitle':issue,'riskLevel':'黄色预警',
                            'rule':'K1 日期与时间表述规范' if kind=='time' else 'K4 标点与文字表述规范',
                            'location':location,'originalSnippet':snippet,'description':description,
                            'suggestion':suggestion,'handleType':'人工确认','sourceRef':ref})
    return details


def overlaps_model(detail,canonical):
    """Replace only a verified, same-source punctuation finding, never a business risk."""
    claim=str(detail.get('issueTitle',''))+' '+str(detail.get('description',''))
    pure_ascii_period=(bool(re.search(r'标点|句号|句点',claim))
                       and not re.search(r'错别字|漏字|多字|重复字|名称|简称|全称|金额|年份',claim))
    if not (is_detail(detail) or pure_ascii_period):return False
    snippet=str(detail.get('originalSnippet') or '')
    location=str(detail.get('location') or '')
    if not snippet:return False
    for item in canonical:
        if source_kind(location)!=source_kind(item['location']):continue
        original=item['originalSnippet']
        if snippet in original or original in snippet:return True
    return False


def row_detail(row,fields,value=str):
    return {name:value(row.get(fields.get('detail'+name[0].upper()+name[1:],'')) or '')
            for name in ('rule','issueTitle','originalSnippet','location','description')}


def unmatched_historical_rows(old_rows,current_rows,fields,value=str):
    """One-to-one matching prevents one remaining error keeping several active.

    Prefer exact coordinates, then unchanged evidence at a shifted location.
    Uncertain matches stay separate rather than merging unrelated K4 findings.
    """
    old={i:row_detail(r,fields,value) for i,r in enumerate(old_rows) if isinstance(r,dict)}
    current={i:row_detail(r,fields,value) for i,r in enumerate(current_rows) if isinstance(r,dict)}
    old={i:d for i,d in old.items() if is_detail(d)}
    current={i:d for i,d in current.items() if is_detail(d)}
    matched=set();used=set()
    for exact in (True,False):
        for i,d in old.items():
            if i in matched:continue
            for j,new in current.items():
                if j in used:continue
                if detail_key(d,exact)==detail_key(new,exact):
                    matched.add(i);used.add(j);break
    return set(old)-matched


