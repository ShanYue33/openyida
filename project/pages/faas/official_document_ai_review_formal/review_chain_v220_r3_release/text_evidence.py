"""Generic lexical/edit/name evidence checks. No vocabulary or entity lists."""
import re
from difflib import SequenceMatcher

VERSION = 'text-evidence-local-v10-source-projection'
POLICY = (
    '文字候选须独立核验，不得把初审的错误类型、解释或改法当作正确答案。'
    '先看原始字形：能猜出句意不等于词语写法正确；也不能因另一个说法更常见而否定原文。'
    '然后比较完整原句及修改后句意，尤其是动作、阶段、状态、否定、时间、数量与责任对象。'
    '替换一个误用字已经能恢复原有词语时，不得为了保留误用字而额外增字构造新的阶段或动作。'
    '改法可能有歧义时必须比较至少两种合理方案，不能机械沿用初审的增字、删字或替换建议。'
    '只有原文明确有错且改法保持原意、上下文支持时才能confirmed。先定位每个独立缺陷。unverifiedLocalOption仅在复查时提供，是待证伪假说。若出现该字段，必须单独比较它与原句的差异，核对插入处的必要性。原句省略合理则不报；若确需补字，options须包含只修改此处的完整原句，其他位置即使错误也必须暂时照抄。editScope限定本次核验的位置，按原文坐标减quoteStart定位，只修改该处，别处原样保留。insertionSite给出待核对的精确边界，结合上下文及前文同一动作的写法，单独判断左右原文之间是否缺字，须说明原文省略是否规范、会否改变关系；不能因别处已发现问题或大意可猜就认可简写，不能仅为润色补字。同一局部缺漏可有多种等义补法，无需唯一答案，提供一种或多种有依据的最小方案；若涉及不同事实或意图无法判明则uncertain。'
    '区分名称身份核验与名称内部的明确语法用字错误。名称长短、近似字符、缩写或大小写差异本身不能证明错字。'
    '若仅纠正名称内承担连接、介词、结构助词等语法功能的一个汉字，原实体身份及实义词保持，且上下文明确支持，按ordinary_word/lexical_norm确认，textCheck.nameEditScope填grammar_only并说明语法功能。此通道不允许猜测姓名、字号、品牌、简称或主体。'
    '专名确认必须有本次可读取来源中的明确标准名称声明，以及适用于同一对象的证据；'
    '普通正文提及另一个名称不是标准名称声明，文档标题/链接不是标准清单内容，附件标题不是附件正文。'
    '仅相似度推测、且没有标准依据的专名候选，返回not_applicable/candidate_disproved，'
    'textCheck.basis=similarity_only；这只否定无证据的错字断言，不证明该名称已核验正确。'
    '如果确有独立证据但上下文不足，则返回uncertain，不得靠编号争议或缺材料取消真实问题。'
    '区分候选无依据与证据存在歧义：完整来源中没有名称标准依据，名称证据对象明确为空或只引用普通提及时，'
    '不应仅因无法核实外部注册资料而保留名称错字候选；返回not_applicable/candidate_disproved。'
    '普通提及即使被填入同一实体证据，也不能代替标准名称依据；不要因此产生待核实名称错误提示。'
    '若有标准名称、同一实体线索或证据冲突，即使不能confirmed也须填写实际证据引文。'
    '来源不完整、证据引文无法定位、已有标准但对象关系不明时保留uncertain，不得视为无依据。'
    '候选nameContextNeedsScope=true时优先区分身份改名与局部语法用字。真正的身份名称更正必须采用proper_name并提供标准和同一对象的证据；独立证明的单字语法纠错可以采用上面的grammar_only通道。'
    'sourceNameStandards逐字摘自documentSources，不是外部知识或初审结论。存在标准声明时须核对其适用对象，'
    '不能仍以没有标准依据为由否定候选。evidenceRecheck=true表示前次忽略了现有标准，只按证据重新核验，'
    '不预设错误；确认错误则给出最小修改，原文正确则明确no_error，证据矛盾则uncertain。'
    'recheckReason=minimal_edit_comparison_missing时，前次选择的增删改法没有比较同一位置的更小替换。'
    '必须结合全文评估phoneticAlternatives中同一位置的方案，把有意义及不成立的方案分别放入options说明理由；'
    '不得直接沿用增字结果，也不得只因编辑距离小就认可错误语义。'
)
SCHEMA = (
    'W5及外部单位名称K4候选的每个verdict还须包含textCheck：'
    '{"kind":"ordinary_word|proper_name|other","basis":"lexical_norm|explicit_name_standard|similarity_only|no_error|insufficient_evidence",'
    '"originalAcceptable":false,"options":[{"correctedSnippet":"对originalSnippet完整原句的修改结果",'
    '"meaningPreserved":true,"contextSupported":true,"reason":"结合完整语境的依据"}],'
    '"nameReference":{"sourceId":"来源id","quote":"明确标准名称声明原文"},'
    '"sameEntityEvidence":{"sourceId":"来源id","quote":"说明为同一对象的原文"}}。'
    '专名无论是否confirmed，只要来源中存在相关证据都应填写；确实无证据时两个对象的sourceId和quote均为空字符串。若为局部语法纠错，加填nameEditScope=grammar_only。'
    '非confirmed的options为空；普通错字提供最小改法。'
    '有多种改法时在options中分别说明是否保留原意与是否有上下文依据，不能仅以通顺作为支持。'
)


def applies(detail):
    rule = str(detail.get('rule') or '')
    ids = set(re.findall(r'(?<![A-Z0-9])[A-Z]\d+(?!\d)', rule.upper()))
    return 'W5' in ids or ('K4' in ids and bool(re.search(r'外部|单位|名称', rule)))


def requires_name_evidence(detail):
    """Route naming claims to name evidence, never use the claim as proof.

    The existing K4 domain and the alleged defect's type are server inputs;
    the independent model may disprove the claim, but cannot change its type
    to bypass evidence checks. No entity strings or correction vocabulary.
    """
    if re.search(r'(?<![A-Z0-9])K4(?!\d)',str(detail.get('rule') or '')):
        return True
    claim=' '.join(str(detail.get(k) or '') for k in ('issueTitle','description','suggestion'))
    return bool(re.search(r'(?:单位|企业|公司|合作方|供应商|客户|部门|人员|品牌|产品|系统|项目)(?:全称|名称|简称)|姓名|人名|签名|专有名(?:称|词)|专名|名称(?:错误|误写|待核验)',claim))


def edits_counterparty_identifier(detail, audit):
    """A proposed Latin identifier edit in a counterparty slot needs name
    evidence even if both models omit the naming label. Surrounding Chinese
    prose and ordinary English spelling are not identifier edits.
    """
    original=str(detail.get('originalSnippet') or '')
    spans=[m.span(1) for m in re.finditer(
        r'(?:与|同|向|由)([A-Za-z][A-Za-z0-9 ()&.\-]{1,80}?)(?=签署|签订|合作|采购|供货)',original)]
    for option in audit.get('options',[]) if isinstance(audit.get('options'),list) else []:
        corrected=option.get('correctedSnippet') if isinstance(option,dict) else None
        if not isinstance(corrected,str):continue
        left=0
        while left<min(len(original),len(corrected)) and original[left]==corrected[left]:left+=1
        right,other=len(original),len(corrected)
        while right>left and other>left and original[right-1]==corrected[other-1]:right-=1;other-=1
        if left==len(original) and left==len(corrected):continue
        if any((left<end and right>start) or (left==right and start<=left<end) for start,end in spans):return True
    return False


def edit_cost(a, b):
    """Levenshtein cost; among equally small edits prefer fewer insertions/deletions."""
    previous = [(j, j) for j in range(len(b)+1)]
    for i, left in enumerate(a, 1):
        current = [(i, i)]
        for j, right in enumerate(b, 1):
            diagonal = previous[j-1]
            current.append(min((diagonal[0]+(left!=right), diagonal[1]),
                               (previous[j][0]+1, previous[j][1]+1),
                               (current[j-1][0]+1, current[j-1][1]+1)))
        previous = current
    return previous[-1]


def literal_evidence(ref, sources):
    if not isinstance(ref, dict) or not isinstance(ref.get('quote'), str) or len(ref['quote'].strip()) < 6:
        return False
    # Unicode space variants are equivalent for evidence lookup only. Characters
    # and punctuation are not normalized, and the source itself is never edited.
    spaces=lambda value:re.sub(r'\s+', ' ',str(value))
    return any(r.get('sourceId') == ref.get('sourceId') and spaces(ref['quote']) in spaces(part)
               for r in (sources or []) for part in r.get('parts', []))


def explicit_standard_declaration(ref, sources):
    # This recognizes evidence structure, not any particular entity name.
    # A mere body mention or a file title cannot be promoted to a standard.
    if not literal_evidence(ref,sources) or ref.get('sourceId')!='body':return False
    return bool(re.search(r'(?:标准|法定|注册|登记|核准|正式)(?:单位|企业|公司)?(?:全称|名称)\s*(?:为|是|[:：])',ref['quote']))


def changed_span(original, corrected):
    start=0
    while start < min(len(original),len(corrected)) and original[start]==corrected[start]:start+=1
    a,b=len(original),len(corrected)
    while a>start and b>start and original[a-1]==corrected[b-1]:a-=1;b-=1
    return original[start:a],corrected[start:b]


def project_to_quote(original, corrected, sources):
    """A model may return the enclosing source sentence instead of the quote.

    Strip only exact, unchanged source context surrounding a unique quotation.
    Never infer or delete context from model text without an original anchor.
    """
    projections=set()
    for source in sources or []:
        for part in source.get('parts',[]):
            for context in [str(part)]+str(part).splitlines()+re.findall(r'[^。！？\n]+[。！？]?',str(part)):
                if context==original or context.count(original)!=1:continue
                start=context.index(original);prefix=context[:start];suffix=context[start+len(original):]
                if corrected.startswith(prefix) and corrected.endswith(suffix) and len(corrected)>len(prefix)+len(suffix):
                    projected=corrected[len(prefix):len(corrected)-len(suffix) if suffix else None]
                    if projected!=corrected and projected!=original:projections.add(projected)
    if len(projections) == 1:
        return next(iter(projections))
    # A model can copy only the end of the preceding clause into a local
    # replacement. Accept a projection only at a unique original position
    # and only when removing that exact context leaves a single substitution.
    old, new = changed_span(original, corrected)
    if len(old) != 1 or len(new) < 7 or len(projections) > 1:
        return corrected
    parts = [part for source in sources or [] for part in source.get('parts', []) if original in part]
    if len(parts) != 1 or parts[0].count(original) != 1:
        return corrected
    start, end = edit_bounds(original, corrected)
    point = parts[0].index(original) + start
    line = parts[0][:point].split('\n')[-1]
    copied = new[:-1]
    if line.endswith(copied) and re.search(r'[，；。！？、]', copied) and new[-1] != old:
        return original[:start] + new[-1] + original[end:]
    return corrected


def repeats_context(original, new, start, end, sources):
    for source in sources or []:
        for part in source.get('parts', []):
            for match in re.finditer(re.escape(original), part):
                left = part[:match.start()+start].split('\n')[-1]
                right = part[match.start()+end:].split('\n')[0]
                if any(left.endswith(new[:n]) or right.startswith(new[-n:])
                       for n in range(4, len(new)+1)):
                    return True
    return False


def scoped_independent_edit(original, corrected, detail, model_reason):
    """Select one independent substitution from a compound model correction.

    The initial detail only identifies which defect the candidate concerns; it
    cannot establish that the defect is real. Both that detail and the separate
    model explanation must explicitly quote the same before/after phrase.
    Ambiguous, adjacent, inserted or deleted edits retain normal review.
    """
    if not original or len(original)!=len(corrected):return None
    changes=[(tag,a,b,c,d) for tag,a,b,c,d in
             SequenceMatcher(None,original,corrected,autojunk=False).get_opcodes()
             if tag!='equal']
    if len(changes)<2 or any(tag!='replace' or b-a!=d-c for tag,a,b,c,d in changes):return None
    detail_quotes=set(re.findall(r'“([^”]+)”',' '.join(str(detail.get(k) or '')
        for k in ('issueTitle','description','suggestion'))))
    model_quotes=set(re.findall(r'“([^”]+)”',str(model_reason or '')))
    matches=[]
    for _,start,end,new_start,new_end in changes:
        for phrase in detail_quotes & model_quotes:
            if original.count(phrase)!=1:continue
            position=original.index(phrase)
            if not (position<=start and end<=position+len(phrase)):continue
            replacement=corrected[position:position+len(phrase)]
            if replacement in detail_quotes and replacement in model_quotes:
                matches.append((start,end,new_start,new_end,phrase,replacement))
                break
    if len(matches)!=1:return None
    start,end,new_start,new_end,phrase,replacement=matches[0]
    return original[:start]+corrected[new_start:new_end]+original[end:],phrase,replacement


def project_to_independent_site(original, corrected, edit_scope):
    """Keep only the previously source-verified edit from a bundled option."""
    if not isinstance(edit_scope,dict) or not isinstance(corrected,str):return None
    ref=edit_scope.get('sourceRef') or {}
    quote_start=edit_scope.get('quoteStart')
    if type(quote_start) is not int or type(ref.get('start')) is not int:return None
    target=ref['start']-quote_start
    if not 0<=target<=len(original):return None
    changes=[(tag,a,b,u,v) for tag,a,b,u,v in
             SequenceMatcher(None,original,corrected,autojunk=False).get_opcodes()
             if tag!='equal']
    if len(changes)<2:return None
    local=[(a,b,u,v) for _,a,b,u,v in changes if a-1<=target<=b+1]
    if len(local)!=1:return None
    a,b,u,v=local[0]
    return original[:a]+corrected[u:v]+original[b:]


def no_name_evidence_in_complete_sources(audit, sources):
    """Absence of a basis is not an unresolved defect. Never infer absence
    from omitted/malformed references, truncated context or an ignored standard.
    """
    for key in ('nameReference', 'sameEntityEvidence'):
        ref = audit.get(key)
        if not isinstance(ref, dict) or any(not isinstance(ref.get(k), str) for k in ('sourceId', 'quote')):
            return False
        present = [bool(ref[k].strip()) for k in ('sourceId','quote')]
        if any(present) and (not all(present) or not literal_evidence(ref,sources)):
            return False
    if not isinstance(sources, list) or not sources:
        return False
    body_seen = False
    for source in sources:
        if not isinstance(source, dict) or source.get('complete') is not True:
            return False
        parts = source.get('parts')
        if not isinstance(parts, list) or not parts or not all(isinstance(p, str) for p in parts):
            return False
        if source.get('sourceId') == 'body':
            body_seen = True
            if any(explicit_standard_declaration({'sourceId': 'body', 'quote': part}, sources)
                   for part in parts if part.strip()):
                return False
    return body_seen


def source_has_name_standard(sources):
    return any(explicit_standard_declaration({'sourceId':'body','quote':part},sources)
               for source in (sources or []) if isinstance(source,dict) and source.get('sourceId')=='body'
               for part in source.get('parts',[]) if isinstance(part,str) and part.strip())


def standard_declarations(sources):
    """Verbatim source sentences only; these are not canonical entity guesses."""
    found=[]
    for source in sources or []:
        if source.get('sourceId')!='body':continue
        for part in source.get('parts',[]):
            for sentence in re.split(r'(?<=[。；\n])',part):
                ref={'sourceId':'body','quote':sentence.strip()}
                if explicit_standard_declaration(ref,sources) and ref not in found:found.append(ref)
    return found


def readable_edit(original, corrected, scoped=None):
    """Only render edits that reproduce the approved quote without guessing a site."""
    full = '建议修改为“' + corrected + '”。'
    word = r"[A-Za-z]+(?:['’-][A-Za-z]+)*"
    before, after = (re.split('(' + word + ')', text) for text in (original, corrected))
    if before[::2] == after[::2]:
        changes = []
        for index, (old, new) in enumerate(zip(before[1::2], after[1::2]), 1):
            if old == new:
                continue
            removed, added = changed_span(old, new)
            reason = ''
            if len(removed) == 1 and not added and removed.isalpha():
                reason = '多写了字母 ' + removed + '，'
            elif len(added) == 1 and not removed and added.isalpha():
                reason = '漏写了字母 ' + added + '，'
            position = '第{}个英文词'.format(index) if before[1::2].count(old) > 1 else ''
            changes.append(position + '“' + old + '”' + reason + '应为“' + new + '”')
        if changes:
            description = '；'.join(changes) + '。'
            if len(description) > 120:
                description = '原文有{}处英文拼写错误，请核对完整修改建议。'.format(len(changes))
            return description, full

    # Prefer a verified term. Without a word boundary, retain the whole clause.
    start, end = edit_bounds(original, corrected)
    left, right = start, end
    separators = '，。！？；、：\n\r'
    while left and original[left-1] not in separators:
        left -= 1
    while right < len(original) and original[right] not in separators:
        right += 1
    clause = original[left:right], corrected[left:right+len(corrected)-len(original)]
    for pair in (scoped, clause):
        if not pair:
            continue
        old, new = pair
        if not old or not new or original.count(old) != 1 or original.replace(old, new, 1) != corrected:
            continue
        if pair == scoped and (len(old) < 2 or re.search('[A-Za-z]', old+new)):
            continue
        suggestion = '将“' + old + '”改为“' + new + '”。'
        if len(suggestion) <= 120:
            return '“' + old + '”应为“' + new + '”。', suggestion
    # Keep a concise, uniquely located neighbourhood for the display fields.
    # The full checked quote and correction remain available for source proof.
    if len(full)>120:
        left=max(0,start-12); right=min(len(original),end+12)
        local=original[left:right]
        replacement=corrected[left:right+len(corrected)-len(original)]
        if local and original.count(local)==1 and original.replace(local,replacement,1)==corrected:
            return '原文该处存在文字错误。','将“'+local+'”改为“'+replacement+'”。'
    return '原文存在文字错误，请核对完整修改建议。', full


def grammar_name_edit(original, corrected, audit):
    # The independent model distinguishes a grammatical connector from an
    # entity-identifying token. Enforce the limited edit mechanically; a
    # similar-looking company/person/product name is not a grammatical edit.
    if audit.get('nameEditScope') != 'grammar_only' or not isinstance(corrected, str):
        return False
    old, new = changed_span(original, corrected)
    return (len(old) == len(new) == 1 and bool(re.fullmatch(r'[\u3400-\u9fff]', old))
            and bool(re.fullmatch(r'[\u3400-\u9fff]', new)))


def check(entry, detail, sources=None, phonetic_alternatives=None, edit_scope=None):
    """Return a bounded decision and optional server-selected suggestion."""
    audit=entry.get('textCheck')
    if not isinstance(audit,dict):return {'decision':'uncertain','reasonCode':'missing_text_evidence'}
    kind,basis=audit.get('kind'),audit.get('basis')
    if kind not in ('ordinary_word','proper_name','other'):
        return {'decision':'uncertain','reasonCode':'invalid_text_evidence'}
    original=str(detail.get('originalSnippet') or '')
    name_claim=requires_name_evidence(detail)
    identifier_edit=edits_counterparty_identifier(detail,audit)
    grammar_only=(name_claim and not identifier_edit and kind in ('ordinary_word','proper_name')
                  and basis=='lexical_norm' and audit.get('nameEditScope')=='grammar_only')
    if grammar_only:
        kind='ordinary_word'
    if (name_claim or identifier_edit) and kind!='proper_name' and not grammar_only:
        if entry.get('decision')=='not_applicable':
            return {'decision':'not_applicable','reasonCode':entry.get('reasonCode')}
        if kind=='ordinary_word' and no_name_evidence_in_complete_sources(audit,sources):
            return {'decision':'not_applicable','reasonCode':'unsupported_name_inference'}
        return {'decision':'uncertain','reasonCode':'name_check_cannot_use_ordinary_word_basis'}
    decision=entry.get('decision')
    if (kind=='proper_name' and decision=='not_applicable' and basis=='insufficient_evidence'
            and source_has_name_standard(sources)):
        return {'decision':'uncertain','reasonCode':'name_standard_ignored'}
    if kind=='proper_name' and basis=='similarity_only':
        # A model's similarity label cannot discard an actual cited standard.
        if (decision != 'not_applicable' and
                (explicit_standard_declaration(audit.get('nameReference'), sources) or source_has_name_standard(sources))):
            return {'decision':'uncertain','reasonCode':'name_basis_conflict'}
        return {'decision':'not_applicable','reasonCode':'unsupported_name_inference'}
    if (kind=='proper_name' and basis=='insufficient_evidence'
            and decision=='uncertain' and entry.get('reasonCode')=='insufficient_evidence'
            and audit.get('options')==[] and no_name_evidence_in_complete_sources(audit,sources)):
        return {'decision':'not_applicable','reasonCode':'unsupported_name_inference'}
    if decision!='confirmed':
        return {'decision':decision,'reasonCode':entry.get('reasonCode')}
    if audit.get('originalAcceptable') is not False:
        return {'decision':'uncertain','reasonCode':'original_error_unproved'}
    if kind=='proper_name':
        if basis=='explicit_name_standard' and literal_evidence(audit.get('nameReference'),sources) and not explicit_standard_declaration(audit.get('nameReference'),sources):
            return {'decision':'not_applicable','reasonCode':'unsupported_name_inference'}
        if basis!='explicit_name_standard' or not all(literal_evidence(audit.get(k),sources) for k in ('nameReference','sameEntityEvidence')):
            return {'decision':'uncertain','reasonCode':'name_evidence_not_verified'}
        if not explicit_standard_declaration(audit.get('nameReference'),sources):
            return {'decision':'uncertain','reasonCode':'name_standard_not_verified'}
    elif kind!='ordinary_word' or basis!='lexical_norm':
        return {'decision':'uncertain','reasonCode':'unsupported_text_basis'}
    options=audit.get('options')
    if not isinstance(options,list):return {'decision':'uncertain','reasonCode':'missing_edit_comparison'}
    valid={};considered=set();space_only=[];scoped_terms={}
    for option in options:
        if not isinstance(option,dict):continue
        corrected=option.get('correctedSnippet')
        if isinstance(corrected,str):
            corrected=project_to_quote(original,corrected,sources)
            if kind=='ordinary_word':
                scoped=scoped_independent_edit(original,corrected,detail,
                    str(entry.get('reason') or '')+' '+str(option.get('reason') or ''))
                if scoped is not None:
                    corrected,old_term,new_term=scoped
                    scoped_terms[corrected]=(old_term,new_term)
                elif edit_scope:
                    projected=project_to_independent_site(original,corrected,edit_scope)
                    if projected is not None:corrected=projected
        if (isinstance(corrected,str) and isinstance(option.get('meaningPreserved'),bool)
                and isinstance(option.get('contextSupported'),bool) and isinstance(option.get('reason'),str)
                and option['reason'].strip()):
            considered.add(corrected)
        if (not isinstance(corrected,str) or not corrected.strip() or corrected==original
                or option.get('meaningPreserved') is not True or option.get('contextSupported') is not True
                or not isinstance(option.get('reason'),str) or not option['reason'].strip()):continue
        old,new=changed_span(original,corrected)
        if max(len(old),len(new))>20 or len(corrected)>len(original)+20:continue
        if len(new) > len(old) + 1:
            # Do not issue an executable rewrite that inserts neighbouring
            # text even if the model labels it a meaning-preserving edit.
            a, b = edit_bounds(original, corrected)
            if repeats_context(original, new, a, b, sources):
                continue
        if grammar_only and not grammar_name_edit(original,corrected,audit):continue
        if re.sub(r'\s','',original)==re.sub(r'\s','',corrected):
            space_only.append(corrected);continue
        if kind=='ordinary_word' and re.findall(r'\d+',original)!=re.findall(r'\d+',corrected):continue
        if edit_scope:
            ref=edit_scope.get('sourceRef') or {}
            quote_start=edit_scope.get('quoteStart')
            if type(quote_start) is not int or type(ref.get('start')) is not int:continue
            target=ref['start']-quote_start
            a,b=edit_bounds(original,corrected)
            if edit_scope.get('insertOnly'):
                if a!=b or a!=target or not re.fullmatch(r'[一-鿿]{1,3}',corrected[a:a+len(corrected)-len(original)]):
                    continue
            elif not a-1<=target<=b+1:continue
        valid[corrected]=edit_cost(original,corrected)
    if not valid:
        if kind=='proper_name' and space_only and name_standard_already_present(audit.get('nameReference'),original,sources):
            return {'decision':'not_applicable','reasonCode':'name_format_not_name_error'}
        return {'decision':'uncertain','reasonCode':'no_supported_minimal_edit'}
    minimum=min(valid.values());best=[text for text,cost in valid.items() if cost==minimum]
    if len(best)!=1:
        # Several equally supported spellings can describe one defect. Only
        # allow this when every correction touches the same source location;
        # unrelated edits or distant alternatives remain uncertain.
        bounds=[edit_bounds(original,text) for text in best]
        tolerance=1 if edit_scope else 0
        if (max(a for a,_ in bounds)-min(a for a,_ in bounds)>tolerance
                or max(b for _,b in bounds)-min(b for _,b in bounds)>tolerance):
            return {'decision':'uncertain','reasonCode':'ambiguous_minimal_edit'}
    selected=best[0];old,new=changed_span(original,selected)
    alternative_unassessed=False
    if kind=='ordinary_word':
        # A compound edit without an independently isolated defect is still
        # ambiguous. A single supported source-local edit is sufficient to
        # report a defect; a dictionary suggestion cannot veto it.
        changes=[x for x in SequenceMatcher(None,original,selected,autojunk=False).get_opcodes()
                 if x[0]!='equal']
        # Multiple English spelling substitutions in one quoted term are a
        # legitimate existing W5 use case. For independent Chinese sites the
        # original candidate must identify the edit or the scope must bind it.
        if (len(changes)>1 and re.search(r'[\u3400-\u9fff]',original)
                and selected not in scoped_terms and not edit_scope):
            return {'decision':'uncertain','reasonCode':'minimal_edit_comparison_missing'}
        left,right=edit_bounds(original,selected)
        for alternative in phonetic_alternatives or []:
            if alternative in considered or edit_cost(original,alternative)>=minimum:continue
            a,b=edit_bounds(original,alternative)
            overlap=(max(left,a)<min(right,b) or (left==right and a<=left<b)
                     or (a==b and left<=a<right))
            if overlap:
                alternative_unassessed=True
                break
    display_old,display_new=scoped_terms.get(selected,(old,new))
    description, suggestion = readable_edit(original, selected, scoped_terms.get(selected))
    if alternative_unassessed and len(best)==1:
        description='原文该处存在文字错误，具体改法结合原意确认。'
        suggestion=suggestion.rstrip('。')+'，具体用字请结合原意确认。'
    if len(best)>1:
        suggestion='原文该处需补正；可行改法包括'+('、'.join('“'+x+'”' for x in best[:3]))+'，具体用字请人工确认。'
    return dict(decision='confirmed',reasonCode='defect_confirmed',suggestion=suggestion,
                issueTitle=('文字存在错误' if alternative_unassessed else
                            '名称存在文字错误' if kind=='proper_name' else
                            '“'+display_old+'”存在错别字' if selected in scoped_terms and len(display_old)<=20 else
                            '文字存在错别字' if old and new else '文字存在漏字' if new else '文字存在多字'),
                description=description if len(best)==1 else '原文有多种可行改法，请结合上下文确认。',
                correctedSnippet=selected,textCheck=audit,alternativeUnassessed=alternative_unassessed,localGrammarEdit=grammar_only)


def edit_bounds(original,corrected):
    start=0
    while start<min(len(original),len(corrected)) and original[start]==corrected[start]:start+=1
    end,other=len(original),len(corrected)
    while end>start and other>start and original[end-1]==corrected[other-1]:end-=1;other-=1
    return start,end


def name_standard_already_present(ref,original,sources):
    if not explicit_standard_declaration(ref,sources):return False
    match=re.search(r'(?:标准|法定|注册|登记|核准|正式)(?:单位|企业|公司)?(?:全称|名称)\s*(?:为|是|[:：])\s*([^。；\n]+)',ref['quote'])
    if not match:return False
    name=match.group(1).strip(' \t“”\"\'')
    compact=lambda value:re.sub(r'\s+','',value)
    return len(compact(name))>=2 and compact(name) in compact(original)
