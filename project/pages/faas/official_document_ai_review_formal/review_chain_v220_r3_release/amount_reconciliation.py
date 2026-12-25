"""Source-bound numeric reconciliation of explicit equations and table totals.

An equation carries original paragraph or cell coordinates, never an LLM's
proposed answer. A table parent compares leaves and printed children so that
a carried subtotal error is not counted twice.
"""
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal, localcontext
from fractions import Fraction

from document_structure import aligned_units

VERSION = 'numeric-reconciliation-v3'
RULE = 'K3 金额、币种及计量单位完整规范'
MAX_EQUATIONS = 300
MAX_CELLS = 6000
MAX_INLINE_CHARS = 200000
MAX_INLINE_TERMS = 16
NUMBER = r'[+\-−]?(?:[0-9]{1,3}(?:,[0-9]{3}){1,6}|[0-9]{1,21})(?:\.[0-9]{1,8})?'
UNIT = r'(?:人民币|CNY|RMB|￥|¥|美元|美金|USD|US\$|欧元|EUR|€|[万亿]?元)'
LITERAL = re.compile(r'(?P<pre>'+UNIT+r')?\s*(?P<n>'+NUMBER+r')\s*(?P<post>'+UNIT+r')?', re.I)
CURRENCY = re.compile(UNIT, re.I)
FOREIGN = re.compile(r'港元|港币|日元|澳元|加元|新元|新加坡元|韩元|台币|澳门元|英镑|卢布|泰铢|印度卢比|(?<!US)\$|\b(?:JPY|GBP|HKD|CAD|AUD|SGD|KRW)\b', re.I)
ADJUSTMENT = re.compile(r'折扣|优惠|税率|税额|税差|税后|税前|汇率|折算|四舍五入|舍[入去]|取整|尾差|抹零|扣减|减免|抵扣|冲抵|不计入|不含在|不参与|另计|另加|另扣|剔除|不纳入|不包括|不包含|价外|折让|暂估|约为|按比例|上限|封顶|精确到|保留.{0,3}位|[％%]')
SUM_ADJUSTMENT = re.compile(r'折扣|优惠|折让|减免|抵扣|冲抵|税差|税后|税前|不计入|不含在|不参与|另计|另加|另扣|剔除|不纳入|不包括|不包含|折算|抹零|扣减|汇率|舍[入去]|尾差|取整|上限|封顶|精确到|保留.{0,3}位')
# Deliberately accept column roles, not matches inside prose such as "余额".
MONEY = re.compile(r'(?:(?:含税|未税|不含税|本次|本期|实际|应付|实付|申请|报销|费用|支出|支付|预估|结算|合同|预算|采购|付款|项目|明细|合计|小计|总计|总){0,3}金额|总价|价款|费用|费用合计|小计金额|金额小计|金额合计|含税总价|不含税总价)')
PRICE = re.compile(r'(?:含税|不含税|未税|采购|销售|结算)?单价')
QUANTITY = re.compile(r'(?:采购|购买|订购|实际|销售|结算)?数量')
DATE = re.compile(r'(?:发生|业务|费用|报销|支付|出行|交易|登记)?(?:日期|时间|月份|年月|月度)')
TOTAL = re.compile(r'(?:(?:(?P<year>\d{4})年)?(?P<month>1[0-2]|0?[1-9])月(?:份)?)?'
                   r'(?P<role>小计|分项合计|合计|总计|总合计|共计|金额合计|金额总计|合计金额|总金额|总计金额)'
                   r'(?:[（(](?P<unit>'+UNIT+r')[)）])?[：:]?(?P<value>(?:'+UNIT+r')?'+NUMBER+r'(?:'+UNIT+r')?)?', re.I)

# Unit evidence for explicit equations. Scale values are exact; units with
# different business meanings (e.g. packs and pieces) never convert by guess.
INLINE_UNITS = {
    '元': ('CNY', 1), '万元': ('CNY', 10000), '亿元': ('CNY', 100000000),
    'rmb': ('CNY', 1), 'cny': ('CNY', 1), '美元': ('USD', 1), 'usd': ('USD', 1),
    '欧元': ('EUR', 1), 'eur': ('EUR', 1), 'pcs': ('pieces', 1), 'pc': ('pieces', 1),
    '件': ('pieces', 1), '个': ('个', 1), '台': ('台', 1), '套': ('套', 1),
    '千件': ('pieces', 1000), '万件': ('pieces', 10000), '万台': ('台', 10000),
    '箱': ('箱', 1), '包': ('包', 1), '只': ('只', 1), '支': ('支', 1),
    '公斤': ('mass', 1000), '千克': ('mass', 1000), 'kg': ('mass', 1000), '㎏': ('mass', 1000),
    '克': ('mass', 1), 'g': ('mass', 1), '吨': ('mass', 1000000), 't': ('mass', 1000000),
    '毫米': ('length', 1), 'mm': ('length', 1), '厘米': ('length', 10), 'cm': ('length', 10),
    '米': ('length', 1000), 'm': ('length', 1000), '平方米': ('area', 10000),
    'm2': ('area', 10000), '㎡': ('area', 10000), '平方厘米': ('area', 1), 'cm2': ('area', 1),
    '%': ('scalar', Fraction(1, 100)),
}
INLINE_UNIT = r'(?:'+'|'.join(map(re.escape, sorted(INLINE_UNITS, key=len, reverse=True)))+r')'
INLINE_ATOM = re.compile(r'(?P<value>'+NUMBER+r')(?:[ \t]*(?P<unit>'+INLINE_UNIT+r'))?', re.I)
INLINE_TERM = NUMBER+r'(?:[ \t]*'+INLINE_UNIT+r')?'
INLINE_OP = r'[+\-−×xX*÷/]'
INLINE_FACTOR = r'(?:\([ \t]*){0,16}'+INLINE_TERM+r'(?:[ \t]*\)){0,16}'
INLINE_EQUATION = re.compile(
    r'(?<![A-Za-z0-9.,+\-−×xX*÷/=%])(?P<lhs>'+INLINE_FACTOR
    +r'(?:[ \t]*'+INLINE_OP+r'[ \t]*'+INLINE_FACTOR+r'){1,'+str(MAX_INLINE_TERMS-1)+r'})'
    +r'[ \t]*=[ \t]*(?P<rhs>'+INLINE_TERM+r')'
    +r'(?![A-Za-z0-9.%])', re.I)
INLINE_OPERATOR = re.compile(r'[ \t]*('+INLINE_OP+r')[ \t]*')
INLINE_APPROX = re.compile(r'约(?:为|等于)|约\s*$|近似|估算|取整|四舍五入|舍入|保留.{0,3}位|精确到|尾差|折算|按汇率')
INLINE_NON_ASSERTION = re.compile(r'例如|示例|样例|错误算式|误写|错写|原误|假设|反例|不成立|不等于')
INLINE_CORRECTION = re.compile(r'误写|错写|应为|更正为|改为|不成立|不等于')
INLINE_CODE = re.compile(r'(?:型号|编号|料号|物料代码|编码|版本|公式编号|日期|网址|链接|参数)[：:]?\s*$',re.I)
INLINE_TITLE = '算式结果与复算不一致'
INLINE_TRANSLATION = {n:n-0xfee0 for n in range(0xff01,0xff5f)}
INLINE_TRANSLATION.update({ord('　'):' ',ord('\u00a0'):' ',ord('²'):'2'})


class Unclear(ValueError):
    """Input is insufficient for a definitive calculation."""


def compact(text):
    return re.sub(r'[\s\u200b\ufeff]+', '', str(text or ''))


def label(cell):
    return '正文表格{}第{}行第{}列'.format(cell['tableId'], cell['row'], cell['column'])


def fmt(number):
    return format(number, '.2f') if number == round(number, 2) else format(number.normalize(), 'f')


def number(text):
    token = text.replace('，', ',').strip()
    if not re.fullmatch(NUMBER, token):
        raise Unclear('unverified_operand')
    return Decimal(token.replace(',', '').replace('−', '-'))


def inline_normalize(text):
    # Full-width digits and symbols normalize one-for-one. Leave expanding
    # compatibility characters alone so offsets still address original text.
    return text.translate(INLINE_TRANSLATION)


def inline_match_lhs(text, match):
    lhs=match['lhs']
    first=match.start()
    # An enclosing pair around the entire equation is prose punctuation.
    # Trim only as many leading opens as the original suffix really closes.
    closing=re.match(r'(?:[ \t]*\))+',text[match.end():match.end()+80])
    wrappers=closing[0].count(')') if closing else 0
    while wrappers and lhs.count('(')>lhs.count(')') and lhs.startswith('('):
        trimmed=lhs[1:].lstrip()
        first+=len(lhs)-len(trimmed)
        lhs=trimmed
        wrappers-=1
    return lhs,first


def inline_operands(match, lhs):
    """Tokenize only the grammar already matched, with a bounded term count."""
    operands, operators, tokens=[], [], []
    cursor=0
    while cursor<len(lhs):
        while lhs[cursor:cursor+1]=='(':
            tokens.append('(')
            cursor+=1
            while cursor<len(lhs) and lhs[cursor] in ' \t':
                cursor+=1
        term=INLINE_ATOM.match(lhs,cursor)
        if not term or len(operands)>=MAX_INLINE_TERMS:
            raise Unclear('inline_expression_budget')
        operands.append((Fraction(number(term['value'])), (term['unit'] or '').lower()))
        tokens.append(len(operands)-1)
        cursor=term.end()
        while cursor<len(lhs):
            close=re.match(r'[ \t]*\)',lhs[cursor:])
            if not close:
                break
            tokens.append(')')
            cursor+=close.end()
        if cursor<len(lhs):
            op=INLINE_OPERATOR.match(lhs,cursor)
            if not op:
                raise Unclear('unverified_operand')
            operators.append(op[1].translate(str.maketrans('−×xX÷','-***/')))
            tokens.append(operators[-1])
            cursor=op.end()
    rhs=INLINE_ATOM.fullmatch(match['rhs'])
    return operands,operators,tokens,(Fraction(number(rhs['value'])),(rhs['unit'] or '').lower())


def inline_value(operands, operators, tokens, rhs):
    """Evaluate exact quantities with conventional precedence and unit roles."""
    printed, result_unit=rhs
    explicit=[u for _,u in operands if u]
    if all(op in ('+','-') for op in operators):
        # A suffix can supply the common unit. Mixed scales need an explicit
        # unit on every operand. Without it the missing scale is ambiguous.
        units=set(explicit+([result_unit] if result_unit else []))
        if len({INLINE_UNITS[u][0] for u in units})>1:
            raise Unclear('inline_unit_ambiguous')
        if len({INLINE_UNITS[u] for u in units})>1 and (not result_unit or any(not u for _,u in operands)):
            raise Unclear('inline_unit_ambiguous')
        result_unit=result_unit or (explicit[0] if explicit else '')
        if result_unit=='%' and any(not u for _,u in operands):
            raise Unclear('inline_unit_ambiguous')
    elif not explicit and result_unit=='%' and '/' not in operators:
        raise Unclear('inline_unit_ambiguous')

    def scale(unit):
        return INLINE_UNITS.get(unit, ('scalar', 1))

    all_add=all(op in ('+','-') for op in operators)
    values=[]
    for value,unit in operands:
        if all_add:
            unit=unit or result_unit
        dimension,factor=scale(unit)
        values.append((value*factor,dimension))
    # Multiplication/division can combine a dimensioned amount with a scalar,
    # or divide quantities of the same dimension. Compound units whose role
    # cannot be established stay pending.
    def combine(op,left,right):
        prev,prior_dimension=left
        value,dimension=right
        if op in ('+','-'):
            if prior_dimension!=dimension:
                raise Unclear('inline_unit_ambiguous')
            return (prev+value if op=='+' else prev-value),dimension
        if op=='/' and not value:
            raise Unclear('inline_division_zero')
        if op=='*':
            if prior_dimension!='scalar' and dimension!='scalar':
                raise Unclear('inline_unit_ambiguous')
            return prev*value,dimension if prior_dimension=='scalar' else prior_dimension
        if dimension!='scalar' and dimension!=prior_dimension:
            raise Unclear('inline_unit_ambiguous')
        return prev/value,'scalar' if dimension==prior_dimension else prior_dimension

    # A single evaluator handles both grouped and ungrouped arithmetic.
    stack,ops=[],[]
    priority={'+':1,'-':1,'*':2,'/':2}
    def reduce():
        if len(stack)<2:
            raise Unclear('inline_expression_ambiguous')
        right=stack.pop()
        stack.append(combine(ops.pop(),stack.pop(),right))
    for token in tokens:
        if isinstance(token,int):
            stack.append(values[token])
        elif token=='(':
            ops.append(token)
        elif token==')':
            while ops and ops[-1]!='(':
                reduce()
            if not ops:
                raise Unclear('inline_expression_ambiguous')
            ops.pop()
        else:
            while ops and ops[-1]!='(' and priority[ops[-1]]>=priority[token]:
                reduce()
            ops.append(token)
    while ops:
        if ops[-1]=='(':
            raise Unclear('inline_expression_ambiguous')
        reduce()
    if len(stack)!=1:
        raise Unclear('inline_expression_ambiguous')
    computed,dimension=stack[0]
    if not all_add and not explicit and result_unit!='%':
        return printed,computed,result_unit
    expected_dimension,factor=scale(result_unit)
    if dimension!=expected_dimension:
        raise Unclear('inline_unit_ambiguous')
    return printed,computed/factor,result_unit


def inline_context(text, start, end):
    # Scope context to the containing sentence, not an unrelated statement.
    prefix=text[max(0,start-80):start]
    suffix=text[end:end+80]
    before=re.split(r'[。；！？;!?\n]',prefix)[-1]
    after=re.split(r'[。；！？;!?\n]',suffix)[0]
    if (INLINE_CODE.search(before) or INLINE_NON_ASSERTION.search(before[-30:])
            or INLINE_CORRECTION.search(after[:30])
            or re.search(r'(?:https?://|[A-Za-z]:[/\\])[^\s]*$',before)
            or re.match(r'\s*\d',after)
            or re.match(r',\d',after)):
        return 'skip'
    if re.search(r'[+\-−×xX*÷/=]\s*$',before):
        return 'partial'
    if (re.match(r'\s*(?:[/=]|[+\-−×xX*÷]\s*[0-9(+\-])',after)
            or re.match(r'\s*[万千亿](?=[一-龥a-zA-Z])',after)):
        return 'unsupported'
    return 'approximate' if (INLINE_APPROX.search(before[-25:]) or INLINE_APPROX.search(after[:25])) else 'exact'


def unit_tokens(text):
    if FOREIGN.search(text):
        raise Unclear('currency_ambiguous')
    return {('美元' if u.upper() in ('美元', '美金', 'USD', 'US$') else
             '欧元' if u.upper() in ('欧元', 'EUR', '€') else
             u if u in ('万元', '亿元') else '元') for u in CURRENCY.findall(text)}


def money(text):
    m = LITERAL.fullmatch(text.strip().replace('，', ','))
    if not m:
        raise Unclear('unverified_operand')
    return number(m['n']), unit_tokens(text)


def header(text):
    raw = compact(text)
    return re.sub(r'[(（\[【][^()（）\[\]【】]{1,18}[)）\]】]$|[/：:](?:'+UNIT+r')$', '', raw, flags=re.I)


def period(text):
    m = re.fullmatch(r'(?:(\d{4})[./年\-])?(\d{1,2})(?:月(?:份)?|[./\-])?(?:(\d{1,2})日?)?', compact(text))
    if not m:
        raise Unclear('period_ambiguous')
    year, month, day = (int(n) if n else None for n in m.groups())
    try:
        date(year or 2000, month, day or 1)
    except ValueError:
        raise Unclear('period_ambiguous') from None
    return year, month


def schema(row):
    names = {col:header(c['text']) for col,c in row.items() if c['text']}
    cols = lambda pattern: [i for i,n in names.items() if pattern.fullmatch(n)]
    amounts, prices, quantities = cols(MONEY), cols(PRICE), cols(QUANTITY)
    if not amounts and prices and quantities:
        amounts = [i for i,n in names.items() if n in ('合计', '小计', '总计')]
    if not amounts or len(names)<2 or any(re.fullmatch(NUMBER, n) for n in names.values()):
        return None
    return dict(amounts=amounts, prices=prices, quantities=quantities, dates=cols(DATE),
                measures=[i for i,n in names.items() if n in ('单位','计量单位','数量单位','计价单位')],
                currencies=[i for i,n in names.items() if n in ('币种','货币','货币单位')], row=row)


def lookup(row, col):
    c = row.get(col)
    if not c or not c['text'].strip():
        raise Unclear('missing_operand')
    if c['rowSpan'] != 1 or c['colSpan'] != 1:
        raise Unclear('merged_operand')
    return c


def match_total(row):
    candidates = []
    for cell in row.values():
        text = cell['text'].strip()
        if not text or len(text)>65 or re.search(r'[0-9]\s+[0-9]',text):
            continue
        m = TOTAL.fullmatch(compact(text))
        if m:
            candidates.append((cell,m))
    return candidates


def ref(cell):
    return {k:cell[k] for k in ('tableId','row','column','sourcePath','text','start','end')}


def anchors(units, complete, structure):
    """Disambiguate identical numbers using editor paths in reading order."""
    if not complete or not structure.get('tableLocationsVerified'):
        return {}
    positions = defaultdict(list)
    for source, start, text, location in units:
        if location and source['kind']=='body':
            positions[location].append((start,start+len(text),text))
    return positions


def _range(rows, col):
    return ('第{}行第{}列'.format(rows[0],col) if len(rows)==1 else
            '第{}至{}行第{}列'.format(rows[0],rows[-1],col))


def source_ref(snapshot, cell):
    source = next(r for r in snapshot['records'] if r['kind']=='body')
    start, end = cell['start'], cell['end']
    if source['text'][start:end] != cell['text'] or len(cell['text'])>60:
        raise Unclear('location_unverified')
    return dict(sourceId=source['sourceId'],kind='body',fieldId=source['fieldId'],
                snapshotSha256=snapshot['sha256'],sourcePath=cell['sourcePath'],
                tableId=cell['tableId'],row=cell['row'],column=cell['column'],start=start,end=end)


def _unit(schema, col, context, rows, target, label_text):
    relevant = [schema['row'][col]['text'],target['text'],label_text,*context]
    for row in rows:
        relevant.append(lookup(row,col)['text'])
        for i in schema['currencies']:
            cur = lookup(row,i)['text']
            if not unit_tokens(cur):
                raise Unclear('currency_ambiguous')
            relevant.append(cur)
    units = set()
    for text in relevant:
        units.update(unit_tokens(text))
    if not units:
        raise Unclear('unit_missing')
    if len(units)!=1:
        raise Unclear('currency_ambiguous')
    return units.pop()


def _product_units(schema, p_col, q_col, price, qty, unit, row):
    p = compact(schema['row'][p_col]['text'])
    q = compact(schema['row'][q_col]['text'])
    p_units = unit_tokens(p) | unit_tokens(price['text'])
    if p_units and p_units!={unit}:
        raise Unclear('currency_ambiguous')
    q_suffix = re.search(r'[（(]([^()（）]+)[）)]$',q)
    count = re.fullmatch(r'('+NUMBER+r')\s*([一-龥a-zA-Z]{0,4})',qty['text'].strip())
    if not count or re.search(r'万|千|百|亿|多|约|余|含|折|半|共',count[2]):
        raise Unclear('unverified_operand')
    # Treat measurement columns as evidence too. Never assume how many
    # pieces are in a pack, or a conversion between area, length and rolls.
    measures = {s for s in (count[2],q_suffix[1] if q_suffix else '') if s}
    for col in schema['measures']:
        measures.add(compact(lookup(row,col)['text']))
    if len(measures)>1 or any(not re.fullmatch(r'[一-龥a-zA-Z]{1,8}',m) for m in measures):
        raise Unclear('quantity_unit_ambiguous')
    divisor = re.search(r'[/／每]([^）)]+)',p)
    if divisor and measures!={divisor[1]}:
        raise Unclear('quantity_unit_ambiguous')
    if not divisor and any(re.search(r'千|万|百|亿',m) for m in measures):
        raise Unclear('quantity_unit_ambiguous')
    if re.search(r'折|应付|实付|支付|预算|申请|本次|本期|报销',header(schema['row'][schema['amounts'][0]]['text'])):
        raise Unclear('adjustment_ambiguous')
    basis = re.compile('不含税|含税|未税')
    if set(basis.findall(p)) != set(basis.findall(schema['row'][schema['amounts'][0]]['text'])):
        raise Unclear('adjustment_ambiguous')
    return number(count[1])


class Ledger:
    def __init__(self, snapshot):
        self.snapshot = snapshot
        self.checks, self.details, self.pending = [], {}, []
        self.projections = {}
        self.issues = set()
        self.inline_candidates = 0

    def defer(self, cell, why, start_row=None):
        location = label(cell)
        key = (location,str(why))
        if key in self.issues:
            return
        self.issues.add(key)
        self.pending.append(dict(reasonCode=str(why),location=location,tableId=cell['tableId'],
                                 startRow=start_row or cell['row'],endRow=cell['row'],
                                 column=cell['column'],quote=cell['text'][:60]))

    def post(self, op, target, unit, printed, computed, inputs, via_children, title, explanation):
        """All values are Decimal in the one explicitly established display unit."""
        for cell in [target]+inputs:
            if 'start' not in cell or self.snapshot_body[cell['start']:cell['end']]!=cell['text']:
                raise Unclear('location_unverified')
        source = source_ref(self.snapshot,target)
        location = label(target)
        delta = printed-computed
        key = (target['tableId'],target['row'],target['column'])
        if key in self.projections:
            raise Unclear('ambiguous_target')
        check = self.record_check(op,location,unit,printed,computed,ref(target),[ref(x) for x in inputs])
        roots = []
        if delta:
            if via_children and sum((x[0] for x in via_children), Decimal(0))==printed:
                roots = list(dict.fromkeys(k for _,keys in via_children for k in keys))
            if roots:
                check.update(status='propagated',carriedFrom=roots)
                for root in roots:
                    detail = self.details[root]
                    detail['description'] += '按明细复算，第{}行{}为{}{}，表填{}{}。'.format(
                        target['row'],title,fmt(computed),unit,fmt(printed),unit)
            else:
                roots = [location]
                difference = '多' if delta>0 else '少'
                self.details[location] = dict(issueTitle=title+'与明细复算不一致',riskLevel='黄色预警',
                    rule=RULE,location=location,originalSnippet=target['text'],sourceRef=source,
                    description='{}为{}{}，表填{}{}，{}{}{}。'.format(
                        explanation,fmt(computed),unit,fmt(printed),unit,difference,fmt(abs(delta)),unit),
                    suggestion=('请核对单价对应的计量单位、数量及相关汇总金额，以原始凭据为准。' if op=='product'
                                else '请核对明细、{}及相关汇总金额，以原始凭据为准。'.format(title)),handleType='人工确认')
        self.projections[key]=(printed,computed,roots)
        return printed,computed,roots

    def record_check(self, op, location, unit, printed, computed, target, inputs):
        if len(self.checks)>=MAX_EQUATIONS:
            raise Unclear('equation_budget')
        delta=printed-computed
        check=dict(operation=op,location=location,unit=unit,printed=fmt(printed),
                   computed=fmt(computed),delta=fmt(delta),target=target,inputs=inputs,
                   status='equal' if not delta else 'difference')
        self.checks.append(check)
        return check

    def defer_inline(self, location, why, quote=''):
        key=(location,why)
        if key not in self.issues:
            self.issues.add(key)
            self.pending.append(dict(reasonCode=why, location=location, tableId='',
                                     sourceKind='explicit', quote=quote[:60]))

    def explicit(self, source, start, text, label, cells):
        normalized=inline_normalize(text)
        for match in INLINE_EQUATION.finditer(normalized):
            lhs,first_offset=inline_match_lhs(normalized,match)
            assertion=inline_context(normalized,first_offset,match.end())
            if assertion=='skip' or re.fullmatch(r'\d{4}[-/]\d{1,2}[-/]\d{1,2}', match['lhs']):
                continue
            first,last=start+first_offset,start+match.end()
            quote=source['text'][first:last]
            line=source['text'].count('\n',0,first)+1
            column=first-source['text'].rfind('\n',0,first)
            location=(label+'第{}字符'.format(first_offset+1) if label else
                      '正文第{}行第{}字符'.format(line,column))
            self.inline_candidates+=1
            try:
                if self.inline_candidates>MAX_EQUATIONS or len(self.checks)>=MAX_EQUATIONS:
                    self.defer_inline('正文算式','equation_budget')
                    break
                if len(quote)>60 or quote!=text[first_offset:match.end()]:
                    raise Unclear('inline_location_unverified')
                if assertion in ('partial','unsupported'):
                    raise Unclear('inline_expression_ambiguous')
                operands,operators,tokens,rhs=inline_operands(match,lhs)
                printed_fraction,computed_fraction,unit=inline_value(operands,operators,tokens,rhs)
                delta=printed_fraction-computed_fraction
                if delta:
                    resolution=Fraction(Decimal(1).scaleb(number(INLINE_ATOM.fullmatch(match['rhs'])['value']).as_tuple().exponent))
                    if assertion=='approximate' or abs(delta)<=resolution/2:
                        raise Unclear('inline_rounding_ambiguous')
                if abs(computed_fraction)>=10**60:
                    raise Unclear('inline_expression_budget')
                # Fractions decide equality. Decimals are only for display;
                # cap recurring decimal tails and retain a nonzero difference.
                printed=Decimal(printed_fraction.numerator)/Decimal(printed_fraction.denominator)
                computed=Decimal(computed_fraction.numerator)/Decimal(computed_fraction.denominator)
                if computed==printed and delta:
                    raise Unclear('inline_rounding_ambiguous')
                source_ref={k:source[k] for k in ('sourceId','kind','fieldId')}
                source_ref.update(snapshotSha256=self.snapshot['sha256'],start=first,end=last)
                table_cell=cells.get(label)
                if label:
                    if not table_cell:
                        raise Unclear('inline_location_unverified')
                    source_ref.update({k:table_cell[k] for k in ('tableId','row','column','sourcePath')})
                target=dict(source_ref,text=quote,tableId=source_ref.get('tableId',''))
                # The entire assertion is in one original unit. Operands do
                # not require further searches or inferred table coordinates.
                check=self.record_check('explicit',location,unit,printed,computed,target,[])
                if delta:
                    difference='多' if delta>0 else '少'
                    display=fmt(computed)
                    if len(display)>32:
                        display='约'+format(computed,'.8g')
                    delta_text=fmt(abs(printed-computed))
                    if len(delta_text)>32:
                        delta_text='约'+format(abs(printed-computed),'.8g')
                    shown_unit=unit
                    self.details[location]=dict(issueTitle=INLINE_TITLE,riskLevel='黄色预警',rule=RULE,
                        location=location,originalSnippet=quote,sourceRef=source_ref,
                        description='按原式复算为{}{}，原文结果为{}{}，{}{}{}。'.format(
                            display,shown_unit,fmt(printed),shown_unit,difference,delta_text,shown_unit),
                        suggestion='请核对原式各项数值、计量单位和计算结果，以原始数据为准。',handleType='人工确认')
            except Unclear as exc:
                self.defer_inline(location,str(exc),quote)

    @property
    def snapshot_body(self):
        return next(r['text'] for r in self.snapshot['records'] if r['kind']=='body')

    def product(self, h, row, col, context):
        if len(h['amounts'])!=1 or len(h['prices'])!=1 or len(h['quantities'])!=1:
            raise Unclear('multiple_amount_roles')
        p, q = h['prices'][0], h['quantities'][0]
        price, qty, target = lookup(row,p),lookup(row,q),lookup(row,col)
        unit = _unit(h,col,context,[row],target,h['row'][p]['text'])
        count = _product_units(h,p,q,price,qty,unit,row)
        value = money(price['text'])[0]
        actual, calc = money(target['text'])[0], value*count
        # Do not infer cent rounding or a unit conversion from the printed result.
        # Unit prices may have been rounded for display before multiplication.
        # Bound the possible effect mathematically; never silently forgive it.
        resolution = Decimal(1).scaleb(min(-2,value.as_tuple().exponent))
        if actual!=calc and (abs(actual-calc)<=abs(count)*resolution/2 or
                             calc!=round(calc,2) or unit in ('万元','亿元')):
            raise Unclear('rounding_ambiguous')
        self.post('product',target,unit,actual,calc,[price,qty],[],'行金额',
                  '按同一计价单位，第{}列单价{}{}乘第{}列数量{}'.format(p,fmt(value),unit,q,qty['text']))

    def sum_rows(self,h,rows,col,marker,target,match,context,children,op):
        if not rows:
            raise Unclear('empty_range')
        if any(c.get('nested') for row in rows for c in row.values()):
            raise Unclear('nested_scope')
        if match['month']:
            if len(h['dates'])!=1:
                raise Unclear('period_ambiguous')
            periods = {period(lookup(row,h['dates'][0])['text']) for row in rows}
            if len(periods)!=1:
                raise Unclear('period_ambiguous')
            y,m = periods.pop()
            if m!=int(match['month']) or (match['year'] and y!=int(match['year'])):
                raise Unclear('period_ambiguous')
        if not match['value'] and (target['colSpan']>1 or target['rowSpan']>1):
            raise Unclear('merged_operand')
        unit = _unit(h,col,context,rows,target,marker['text'])
        actual = money(match['value'] or target['text'])[0]
        cells = [lookup(row,col) for row in rows]
        entries = []
        for cell in cells:
            value = money(cell['text'])[0]
            entries.append(self.projections.get((cell['tableId'],cell['row'],col),(value,value,[])))
        computed = sum(x[1] for x in entries)
        if actual!=computed and (unit in ('万元','亿元') or
                                 any(x[1]!=round(x[1],2) for x in entries)):
            raise Unclear('rounding_ambiguous')
        # A grand total may sum group statements or add all printed line items.
        if not children or sum(x[0] for x in children)!=actual:
            children=entries
        title = '小计' if op=='subtotal' else '合计'
        return self.post(op,target,unit,actual,computed,cells,[(v,roots) for v,_,roots in children],title,
                         '{}共{}笔合计'.format(_range([c['row'] for c in cells],col),len(cells)))

    def conversion(self, rows, external_note):
        """Use a single row and matching role headers, never a nearby number."""
        if not rows:
            return
        heads = next(iter(rows.values()))
        rates = [i for i, cell in heads.items() if re.fullmatch(
            r'(?:\d{4}年(?:\d{1,2}月)?)?(?:折算|兑换)?汇率', compact(cell['text']))]
        if len(rates) != 1:
            return
        roles = defaultdict(dict)
        for i, cell in heads.items():
            m = re.fullmatch(r'(.+?)(?:[（(])?(USD|EUR|GBP|JPY|HKD|CNY|RMB|人民币|美元|欧元|英镑)(?:[）)])?',
                             compact(cell['text']).upper())
            if m:
                currency = {'CNY':'RMB','人民币':'RMB','美元':'USD','欧元':'EUR','英镑':'GBP'}.get(m[2], m[2])
                if currency in roles[m[1]]:
                    roles[m[1]][currency] = None
                else:
                    roles[m[1]][currency] = i
        # A direction statement may describe how to use the rates in the
        # table. It cannot supply an absent rate or override a row's currency.
        def direction_only(note):
            clauses = [s for s in re.split(r'[。；;，,\n]', compact(note)) if s
                       and (ADJUSTMENT.search(s) or re.search(r'调整|手续费|倒数|反向|另行|按比例|加收|扣除', s))]
            return bool(clauses) and all(re.fullmatch(
                r'(?:各币种|外币|原币|(?:上述|各项)?(?:外币|原币)?金额)?(?:均|统一)?'
                r'(?:按|依据|根据)(?:当月|本月|当期|本期|表中|表列|当日|结算日)?'
                r'汇率(?:折算|换算)(?:为|成|至)(?:人民币|RMB|CNY)', clause, re.I)
                for clause in clauses)

        for role, columns in roles.items():
            if not role.endswith(('金额','余额','总价','价款','费用')) or not columns.get('RMB') or len(columns) != 2 or not all(columns.values()):
                continue
            foreign = next(k for k in columns if k != 'RMB')
            for row in list(rows.values())[1:]:
                target = row.get(columns['RMB'])
                if not target or not target['text'].strip():
                    continue
                try:
                    price, source, target = (lookup(row, col) for col in
                                              (rates[0], columns[foreign], columns['RMB']))
                    if any(c.get('nested') or 'start' not in c or c['rowSpan'] != 1 or c['colSpan'] != 1
                           for c in (source, target, price, heads[rates[0]], heads[columns[foreign]], heads[columns['RMB']])):
                        raise Unclear('location_unverified')
                    if (any(not direction_only(note) for note in external_note)
                            or any(re.search(r'折算|换算|汇率|调整|取整|舍入|尾差|折扣|优惠|反向|倒数', cell['text'])
                                   for cell in row.values() if cell is not price)):
                        raise Unclear('adjustment_ambiguous')
                    # A rate label attaches to its own currency. Reject mixed
                    # directions, duplicate rates and unlabelled amounts.
                    rate_text = compact(price['text']).upper()
                    pattern = r'([A-Z]{3})[:：]?(' + NUMBER + r')'
                    pairs = re.findall(pattern, rate_text)
                    if not re.fullmatch(r'(?:'+pattern+r'[,，;；、/]?)+', rate_text):
                        raise Unclear('currency_ambiguous')
                    matches = [number(v) for k, v in pairs if k == foreign]
                    if len(matches) != 1 or matches[0] <= 0 or any(number(v) <= 0 for _,v in pairs):
                        raise Unclear('currency_ambiguous')
                    def amount(cell, currency):
                        m = re.fullmatch('('+NUMBER+r')([万亿]?)([A-Z]{3}|人民币|美元|欧元|英镑|日元|港元|元)?',
                                         compact(cell['text']).upper())
                        if not m:
                            raise Unclear('unverified_operand')
                        units = {'美元':'USD', '欧元':'EUR', '英镑':'GBP', '日元':'JPY', '港元':'HKD',
                                 '人民币':'RMB', '元':'RMB', 'CNY':'RMB'}
                        if m[3] and units.get(m[3], m[3]) != currency:
                            raise Unclear('currency_ambiguous')
                        return number(m[1]), {'':1,'万':10000,'亿':100000000}[m[2]], m[2]
                    value, scale, _ = amount(source, foreign)
                    printed, output_scale, suffix = amount(target, 'RMB')
                    computed = value * scale * matches[0] / output_scale
                    if printed != computed and (not value or abs(printed-computed) <= Decimal(1).scaleb(printed.as_tuple().exponent)/2):
                        raise Unclear('rounding_ambiguous')
                    self.post('conversion', target, suffix+'元', printed, computed, [source, price], [],
                              '汇率换算结果', '按同一行{}金额{}及汇率{}复算'.format(foreign, source['text'], matches[0]))
                    self.checks[-1].update(currency=foreign, rate=str(matches[0]), role=role)
                    # Keep the exact row for a whole-row claim. Only use it
                    # when all cells, including the item label, are aligned.
                    cells = [cell for _, cell in sorted(row.items()) if cell['text'].strip()]
                    if all('start' in c and not c['nested'] and c['rowSpan'] == c['colSpan'] == 1
                           for c in cells):
                        start, end = cells[0]['start'], cells[-1]['end']
                        line = self.snapshot_body[start:end]
                        if (compact(line) == compact(''.join(c['text'] for c in cells))
                                and self.snapshot_body.count(line) == 1):
                            self.checks[-1]['rowText'] = line
                    if label(target) in self.details:
                        self.details[label(target)]['suggestion'] = '请核对同一行的原币金额、汇率和折算结果。'
                except Unclear as exc:
                    self.defer(target, exc)

    def table(self, table, positions, nested, external_note, advice=None):
        rows=defaultdict(dict)
        grid=table.get('editorColumns')
        if grid=={}:
            positions={}
        for raw in table['cells']:
            cell=dict(raw,tableId=table['tableId'])
            cell['nested']=any(x.startswith(cell['sourcePath']+'/') for x in nested)
            spans=positions.get(label(cell),[])
            if spans:
                start, end = spans[0][0], spans[-1][1]
                if self.snapshot_body[start:end] == cell['text'] and all(
                        self.snapshot_body[a:b] == text for a, b, text in spans):
                    cell['start'], cell['end'] = start, end
            cell['column']=(grid or {}).get(cell['sourcePath'],cell['column'])
            if cell['column']:
                rows[cell['row']][cell['column']]=cell
        if not rows:
            return
        self.conversion(rows, external_note)
        h=None
        blocks, group, statements = [], [], []
        context=[]
        # A tax breakdown of the declared total does not change line
        # pricing. Keep all other adjustment statements conservative.
        def total_breakdown(note):
            return (bool(re.search(r'价税合计|含税总额|含税合计', note))
                    and bool(re.search(r'不含税金额|未税金额', note))
                    and bool(re.search(r'税额', note))
                    and not re.search(r'单价|每行|逐行|每项|另计|另加|折扣|折让|扣减|优惠|汇率|折算|按比例|税前|税后|取整|舍入|尾差|调整', note))
        local_notes = [note for note in external_note if not total_breakdown(note)]
        table_adjustment = ADJUSTMENT.search(table.get('text',''))
        caution = bool(local_notes or table_adjustment)
        sum_caution=bool(SUM_ADJUSTMENT.search(table.get('text','')) or
                         any(SUM_ADJUSTMENT.search(note) for note in external_note))
        unsafe=''
        for idx,row in rows.items():
            active=[c for c in row.values() if c['text'].strip()]
            if not active or all(re.fullmatch(r'[/／—\-–\s]+',c['text']) for c in active):
                continue
            new=schema(row)
            if new:
                # A repeated heading is part of the same section only when
                # cell texts and columns agree. Other sections start over.
                if h and [(i,v['text']) for i,v in h['row'].items()]==[(i,v['text']) for i,v in row.items()]:
                    continue
                if h and (blocks or group):
                    unsafe='section_ambiguous'
                h=new
                blocks,group,statements=[],[],[]
                continue
            if h is None:
                for cell in active:
                    context.extend(re.findall(r'(?:币种|货币|单位)\s*[：:]\s*([^\s，。；;]+)',cell['text']))
                continue
            totals=match_total(row)
            col=h['amounts'][0]
            first=active[0]
            if totals:
                marker,match=totals[0]
                is_sub=match['role'] in ('小计','分项合计') or (match['month'] and match['role']=='合计')
                scope=group if is_sub else blocks+group
                target=marker if match['value'] else (row.get(col) or marker)
                try:
                    if not positions or 'start' not in marker:
                        raise Unclear('location_unverified')
                    if sum_caution:
                        raise Unclear('adjustment_ambiguous')
                    if unsafe:
                        raise Unclear(unsafe)
                    if len(totals)!=1 or len(h['amounts'])!=1:
                        raise Unclear('multiple_amount_roles')
                    if match['value'] and row.get(col) and row[col] is not marker and row[col]['text'].strip():
                        raise Unclear('ambiguous_target')
                    if not match['value']:
                        target=lookup(row,col)
                    if statements and not is_sub and group:
                        raise Unclear('section_ambiguous')
                    result=self.sum_rows(h,scope,col,marker,target,match,context,statements if not is_sub else [],
                                         'subtotal' if is_sub else 'total')
                    if is_sub:
                        statements.append(result)
                except Unclear as exc:
                    self.defer(target if target['text'] else marker,exc,
                               next(iter(scope[0].values()))['row'] if scope else idx)
                    if is_sub:
                        unsafe='incomplete_subtotal'
                if is_sub:
                    blocks.extend(group)
                    group=[]
                else:
                    blocks,group,statements=[],[],[]
                    unsafe=''
                continue
            if any(re.search(r'小计|合计|总计|累计|结转|其中[：:]|^共计', c['text']) for c in active):
                unsafe='section_ambiguous'
                if any(re.search(r'\d',c['text']) for c in active):
                    self.defer(first,'adjustment_ambiguous' if sum_caution else unsafe)
                continue
            # Keep incomplete entries in the range: never silently sum a subset.
            group.append(row)
            if h['prices'] and h['quantities'] and any(row.get(i,{}).get('text') for i in [col,*h['prices'],*h['quantities']]):
                try:
                    if not positions:
                        raise Unclear('location_unverified')
                    if caution:
                        target = row.get(col) or first
                        decision = (advice or {}).get(label(target), {})
                        quote = decision.get('quote', '')
                        # An advisory decision can only resolve the specific
                        # relation with a literal, relevant source statement.
                        notes = [n for n in local_notes if quote and quote in n]
                        if (not table_adjustment and len(notes) == len(local_notes) == 1
                                and len(quote) >= 6 and self.snapshot_body.count(quote) == 1):
                            if decision.get('decision') == 'excluded' and re.search(
                                    r'不按.{0,10}(?:相乘|乘积|数量)|不适用.{0,8}(?:相乘|乘积)', quote):
                                continue
                            if (decision.get('decision') == 'comparable'
                                    and re.search(r'单价.{0,8}(?:乘|×).{0,5}数量|数量.{0,8}(?:乘|×).{0,5}单价', quote)
                                    and not re.search(r'不按|不适用|调整|折扣|优惠|税前|税后|另计|扣减|舍入|尾差', quote)):
                                self.product(h,row,col,context)
                                continue
                        raise Unclear('adjustment_ambiguous')
                    self.product(h,row,col,context)
                except Unclear as exc:
                    self.defer(row.get(col) or first,exc)
        # No total line means there is no asserted sum to contradict.

    def output(self):
        return dict(version=VERSION,sourceSnapshotSha256=self.snapshot['sha256'],
                    checks=self.checks,details=list(self.details.values()),pending=self.pending,
                    inlineCandidateCount=self.inline_candidates)


def reconcile(snapshot, structure, scope=None):
    ledger=Ledger(snapshot)
    tables=[b for b in structure.get('blocks',[]) if b['type']=='table']
    body=next((r['text'] for r in snapshot['records'] if r['kind']=='body'),'')
    has_equation='=' in body or '＝' in body
    if not tables and not has_equation:
        return ledger.output()
    within_budget=sum(len(t['cells']) for t in tables)<=MAX_CELLS
    if not within_budget:
        ledger.pending.append(dict(reasonCode='table_budget',location='正文表格',tableId='',startRow=1,endRow=0))
    if has_equation and len(body)>MAX_INLINE_CHARS:
        ledger.defer_inline('正文算式','inline_expression_budget')
        has_equation=False
    if not tables and not has_equation:
        return ledger.output()
    if not within_budget:
        if has_equation:
            ledger.defer_inline('正文算式','inline_location_unverified')
        return ledger.output()
    units,complete=aligned_units(snapshot,structure)
    paths={b['sourcePath'] for b in tables}
    positions=anchors(units,complete,structure)
    caution=[b['text'] for b in structure.get('blocks',[]) if b['type']=='paragraph'
             and ADJUSTMENT.search(b['text'])
             and re.search(r'金额|合计|总计|单价|小计|表格|上述|下表|费用|价款|明细',b['text'])]
    with localcontext() as ctx:
        ctx.prec=72
        for table in tables:
            advice = (scope or {}).get(table['tableId'], {}).get('advice', {})
            ledger.table(table,positions,paths,caution,advice)
        if has_equation:
            if not complete:
                ledger.defer_inline('正文算式','inline_location_unverified')
            else:
                cells={label(dict(cell,tableId=table['tableId'])):dict(cell,tableId=table['tableId'])
                       for table in tables for cell in table['cells']} if structure.get('tableLocationsVerified') else {}
                for source,start,text,location in units:
                    if source['kind']=='body' and ('=' in text or '＝' in text):
                        ledger.explicit(source,start,text,location,cells)
                        if ledger.inline_candidates>MAX_EQUATIONS:
                            break
    return ledger.output()


def inline_equation_for(detail, report):
    """Use the verified assertion to retire a pure, location-bound AI claim."""
    claim=' '.join(str(detail.get(k) or '') for k in ('issueTitle','description'))
    if (not re.search(r'计算|算式|复算|等式|合计|小计|加总|求和|相加|相减|相乘|乘积|除法|总和|总计|之和',claim)
            or not re.search(r'错误|有误|不符|不一致|不等|不对|差额|偏差|错算|多计|少计|不准确|不成立',claim)
            or re.search(r'标题|附件|台账|盘点表|合同金额|(?:正文|表格).*与.*(?:正文|表格)|币种|单位不|漏字|错别字|标点|重复字|预算|累计|大写|税率|时点|日期|同时|另外|此外|并且',claim)):
        return None
    quote=inline_normalize(str(detail.get('originalSnippet') or ''))
    quoted={compact(quote[inline_match_lhs(quote,q)[1]:q.end()]) for q in INLINE_EQUATION.finditer(quote)}
    if not quoted:
        return None
    location=str(detail.get('location') or '')
    if '附件' in location or '标题' in location:
        return None
    hits=[]
    matched=set()
    for check in report['checks']:
        if check['operation']!='explicit':
            continue
        target=compact(inline_normalize(check['target']['text']))
        # A complete left-hand expression and result can be quoted without
        # its trailing unit. Do not route a bare number or a partial formula.
        formula=INLINE_EQUATION.fullmatch(target)
        bare=target[:-len(formula['rhs'])]+INLINE_ATOM.fullmatch(formula['rhs'])['value'] if formula else ''
        corresponding=quoted.intersection((target,bare))
        if not corresponding:
            continue
        if location.startswith('正文表格') and not check['location'].startswith('正文表格'):
            continue
        if re.search(r'正文第\d+行',location) and re.search(r'正文第\d+行',location)[0] not in check['location']:
            continue
        hits.append(check)
        matched.update(corresponding)
    if not hits or matched!=quoted:
        return None
    return dict(hits[0],matchedLocations=[h['location'] for h in hits],
                supportingLocations=[h['location'] for h in hits])


def verified_numeric_edit(detail, report):
    """Bind a W5 numeric replacement to the exact verified result it edits.

    The spelling pass may quote an entire row while its actual edit concerns
    only the numeric result cell. Reuse the ledger when the proposed edit
    repairs that result, or claims a calculation error on an already equal
    result. A different number, unit, source site or business claim remains
    with the ordinary evidence gate.
    """
    edit=detail.get('_w5Edit') or {}
    source=detail.get('sourceRef') or {}
    if (not re.search(r'(?<![A-Z0-9])W5(?!\d)',str(detail.get('rule') or ''))
            or edit.get('sourceId')!='body' or source.get('sourceId')!='body'
            or source.get('snapshotSha256')!=report.get('sourceSnapshotSha256')):
        return None
    old,new=edit.get('typo'),edit.get('replacement')
    start=edit.get('start')
    if not isinstance(old,str) or not isinstance(new,str) or type(start) is not int:
        return None
    if not (type(source.get('start')) is int and type(source.get('end')) is int
            and source['start']<=start<=start+len(old)<=source['end']):
        return None
    quote=str(detail.get('originalSnippet') or '')
    relative=start-source['start']
    if quote[relative:relative+len(old)]!=old:
        return None
    old_token=INLINE_ATOM.fullmatch(inline_normalize(old))
    new_token=INLINE_ATOM.fullmatch(inline_normalize(new))
    if not old_token or not new_token:
        return None
    if (old_token['unit'] or '').lower()!=(new_token['unit'] or '').lower():
        return None
    printed=number(old_token['value'])
    replacement=number(new_token['value'])
    claim=str(detail.get('description') or '')
    if (replacement==printed or re.search(r'标题|附件|台账|发票|合同金额|申请金额|不同期间|另一处|币种|单位不|漏字|重复字|标点',claim)
            or not re.search(r'计算|复算|算式|等式|合计|小计|求和|加总|相加|相减|相乘|乘积|除法|单价.{0,12}数量|数量.{0,12}单价',claim)):
        return None
    hits=[]
    for check in report['checks']:
        target=check['target']
        if (type(target.get('start')) is not int or type(target.get('end')) is not int
                or not target['start']<=start<=start+len(old)<=target['end']
                or Decimal(check['printed'])!=printed):
            continue
        offset=start-target['start']
        text=target['text']
        if text[offset:offset+len(old)]!=old:
            continue
        normalized=inline_normalize(text)
        result=INLINE_ATOM.match(normalized,offset)
        if not result or (offset and normalized[offset-1] in '0123456789.,'):
            continue
        if offset+len(old) not in (result.end('value'),result.end()):
            continue
        if check['operation']=='explicit':
            eq=INLINE_EQUATION.fullmatch(normalized)
            if not eq or eq.start('rhs')!=offset:
                continue
        if check['status']!='equal' and Decimal(check['computed'])!=replacement:
            continue
        hits.append(check)
    if len(hits)!=1:
        return None
    check=hits[0]
    return {k:check[k] for k in ('operation','location','status','printed','computed','unit')}


def conversion_anchor(check, quote, location):
    if not quote or check['operation'] != 'conversion':
        return False
    target = check['target']
    rate = check['inputs'][1]
    if quote == compact(rate['text']):
        return not location.startswith('正文表格') or location in (check['location'], label(rate))
    if quote != compact(check.get('rowText')):
        return False
    # Match the original table and row, including common address spellings.
    # A separate cell or a cross-source comparison is not this equation.
    match = re.fullmatch(r'正文表(?:格)?(T\d+)第?(\d+)行|正文表(?:格)?(T\d+)行(\d+)', location)
    if not match:
        return False
    table, row = match.groups()[:2] if match[1] else match.groups()[2:]
    return table == target['tableId'] and int(row) == target['row']


def equation_for(detail, report):
    """Route a pure arithmetic claim to its source-backed equation(s).

    A model may quote a subtotal and its grand total as one allegation.
    Reconciliation, not the number of quoted cells, determines risk count.
    A mixed claim or ambiguous anchor retains independent review.
    """
    text = str(detail.get('issueTitle') or '') + ' ' + str(detail.get('description') or '')
    if ('汇率' in text or '折算' in text) and not re.search(
            r'标题|摘要|附件|日期|月份|期限|税率|税务|单位缺失|错别字|漏字|标点|另外|此外|并且', text):
        quote = compact(detail.get('originalSnippet'))
        matches = [check for check in report['checks']
                   if conversion_anchor(check, quote, compact(detail.get('location')))
                   and (check['role'] in text or re.search(r'汇率.{0,8}(?:对应|匹配|用途|选择)', text))
                   and not re.search(r'同时.{0,12}(?:有误|不符|冲突|缺失|错误|不一致)', text)
                   and not re.search(r'另一|其他|不同事项|另行|借款|付款|预算|合同|收款|本期|累计', text)]
        if len(matches) == 1:
            check = matches[0]
            return dict(check, matchedLocations=[check['location']], supportingLocations=[check['location']])
    inline=inline_equation_for(detail,report)
    if inline:
        return inline
    title=str(detail.get('issueTitle') or '')
    description=str(detail.get('description') or '')
    text=title+' '+description
    # A qualified table address is one source, not a comparison between
    # prose and a table. Keep actual source-to-source claims separate.
    contexts=re.sub(r'正文(?:中|内)?(?:的)?表(?:格)?(?=T\d+|第\d+行|中|内|的)', '表', text)
    if (not re.search(r'合计|小计|求和|加总|汇总|总计|总和|相乘|乘积|单价.{0,12}(?:乘|数量|[×*])|数量.{0,10}单价',text)
            or not re.search(r'不符|不一[致样]|不等|有误|错误|差异|差额|不对|错算|多计|少计|偏差|不准确|不匹配|冲突|矛盾',text)
            or re.search(r'正文.{0,12}表|表.{0,12}正文|标题|附件|申请金额|合同金额|累计|本次|预算|大写|大小写|错别字|标点|漏字|税率|单位不|币种|比例|文字错误|重复字|[％%]', contexts)
            or not re.search(r'加总|求和|之和|明细|合计数|计算|合计有误|相乘|乘积|[×*]|复算|汇总|总和|多计|少计',text)):
        return None
    quote=str(detail.get('originalSnippet') or '').strip()
    hits=[]
    for check in report['checks']:
        if check['operation']=='explicit':
            continue
        cell=check['target']
        if not quote or cell['text'] not in quote:
            continue
        if quote!=cell['text'] and not re.search(r'(?<![\d.,+\-−])'+re.escape(cell['text'])+r'(?![\d.,])',quote):
            continue
        hits.append(check)
    if (not hits or len({h['target']['tableId'] for h in hits})!=1
            or len({h['unit'] for h in hits})!=1
            or len({h['target']['text'] for h in hits})!=len(hits)):
        return None
    # Include the other end of a *proven* carry even if only one end was
    # quoted, but never extend from a coincidentally equal number.
    locations={h['location'] for h in hits}
    roots={root for h in hits for root in h.get('carriedFrom',[])}
    linked=[h for h in report['checks'] if h['operation']!='explicit' and (h['location'] in locations|roots
            or locations.intersection(h.get('carriedFrom',())))]
    # A total may be explained using any of its verified subtotals, including
    # correct ones with no carried error. Prove containment from unique leaf
    # paths, never from the relative proximity of numbers in the document.
    scopes=[(h['operation'],{c['sourcePath'] for c in h['inputs']}) for h in linked
            if h['operation'] in ('subtotal','total')]
    covered={h['location'] for h in linked}
    for h in report['checks']:
        if (h['operation']=='explicit' or h['location'] in covered or h['unit']!=hits[0]['unit']
                or h['target']['tableId']!=hits[0]['target']['tableId']):
            continue
        if h['operation']=='product':
            belongs=any(h['target']['sourcePath'] in paths for _,paths in scopes)
        elif h['operation']=='subtotal':
            group={c['sourcePath'] for c in h['inputs']}
            belongs=bool(group) and any(op=='total' and group<=paths for op,paths in scopes)
        else:
            belongs=False
        if belongs:
            linked.append(h)
    allowed=set()
    for h in linked:
        allowed.update(Decimal(h[k]) for k in ('printed','computed','delta'))
        allowed.add(abs(Decimal(h['delta'])))
        for cell in (h['inputs'][:1] if h['operation']=='product' else h['inputs']):
            try:
                allowed.add(money(cell['text'])[0])
            except Unclear:
                continue
    figures=re.findall(r'(?<![\d.,+\-−])('+NUMBER+r')\s*((?:万|亿|美|欧)?元)',text+' '+quote)
    if any(number(s) not in allowed or unit!=hits[0]['unit'] for s,unit in figures):
        return None
    return dict(hits[0],matchedLocations=[h['location'] for h in hits],
                supportingLocations=[h['location'] for h in linked])


def equation_for_evidence(evidence, report, snapshot):
    """A proved operand and its result have different arithmetic roles.

    Reuse the existing exact ledger after the semantic model names its two
    source amounts. A unique literal span in the same verified equation is
    required for each amount. Independently quoted values or ambiguous cells
    continue through the ordinary monetary-conflict review.
    """
    if not isinstance(evidence,list) or len(evidence)!=2:
        return None
    body=next((r['text'] for r in snapshot['records'] if r['kind']=='body'),'')
    spans=[]
    for item in evidence:
        if not isinstance(item,dict) or item.get('sourceId')!='body':
            return None
        quote,token=item.get('quote'),item.get('amountText')
        if not isinstance(quote,str) or not quote or not isinstance(token,str) or not token:
            return None
        offset=body.find(quote)
        if offset<0 or body.find(quote,offset+1)!=-1:
            return None
        matches=list(re.finditer(r'(?<![\d.,+\-−])'+re.escape(token)+r'(?![\d.,万亿])',quote))
        if len(matches)!=1:
            return None
        spans.append((offset+matches[0].start(),offset+matches[0].end()))
    if spans[0]==spans[1]:
        return None
    def belongs(span,cell):
        a,b=cell.get('start'),cell.get('end')
        return (type(a) is int and type(b) is int and a<=span[0]<span[1]<=b
                and body[a:b]==cell.get('text'))
    for check in report['checks']:
        if check['operation'] not in ('product','subtotal','total','conversion') or check.get('status') not in ('equal','difference','propagated'):
            continue
        target=check['target']
        for operand in check['inputs']:
            if any(belongs(a,target) and belongs(b,operand) for a,b in (spans,spans[::-1])):
                return check
    return None


SCOPE_REASONS={'adjustment_ambiguous','currency_ambiguous','rounding_ambiguous','period_ambiguous',
               'multiple_amount_roles','quantity_unit_ambiguous','unit_missing','section_ambiguous'}
REASONS={
    'context_budget':'上下文超出输入上限，未送审',
    'call_failed':'模型调用失败','scope_call_budget':'本轮表格复核调用额度已用尽',
    'scope_unverified':'金额口径复核返回未能验证',
    'invalid_json':'金额复核返回格式无效','insufficient_evidence':'同一事项、用途或期间证据不足',
    'cross_row_amount_quote':'金额引文跨越不同行，需核对比较的金额和所属项目',
    'unverified_operand':'金额或数量无法逐项读取','missing_operand':'明细缺少可核算的数值',
    'adjustment_ambiguous':'计价或调整口径待核','rounding_ambiguous':'请核对金额精度及舍入规则',
    'period_ambiguous':'请核对小计与明细所属期间','currency_ambiguous':'请核对币种、金额单位或折算口径',
    'unit_missing':'未定位金额单位','quantity_unit_ambiguous':'请核对数量和单价的计量单位',
    'multiple_amount_roles':'请核对汇总使用的金额列','merged_operand':'合并金额单元格归属待核',
    'location_unverified':'未核准原表行列位置','ambiguous_target':'汇总值位置不唯一',
    'empty_range':'未定位汇总所含明细','section_ambiguous':'请核对合计的明细范围',
    'incomplete_subtotal':'上级汇总所含小计未核完','nested_scope':'内外表核算范围待核',
    'equation_budget':'复算条目超过本轮上限','table_budget':'表格过大，未完成金额复算',
    'inline_expression_budget':'正文算式长度或运算项超过本轮复算范围',
    'inline_location_unverified':'未核准正文算式原文位置',
    'inline_expression_ambiguous':'算式运算范围、连续等式或复合单位待核',
    'inline_unit_ambiguous':'算式单位或换算口径待核',
    'inline_division_zero':'算式除数为零，请核对原始数据',
    'inline_rounding_ambiguous':'算式涉及近似值或舍入，请核实精度',
}


def pending_summary(pending):
    positions=[]
    for x in pending[:3]:
        why=REASONS.get(x['reasonCode'],'金额引文、单位或复核证据未核准')
        if x.get('scopeReason'):
            why+='，'+REASONS.get(x['scopeReason'],'口径复核证据不足')
        if x.get('reasonCode')=='context_budget' and x.get('inputChars'):
            why+='（{}字，上限{}字）'.format(x['inputChars'],x['inputLimit'])
            if x.get('unchecked'):
                why+='，语义复核未覆盖'+x['unchecked']
        where=x['location'] or '金额相关原文'
        if x.get('startRow') and x['startRow']!=x.get('endRow'):
            where+='（涉及第{}至{}行）'.format(x['startRow'],x['endRow'])
        positions.append(where+'，'+why)
    return '；'.join(positions)+('等' if len(pending)>3 else '')
