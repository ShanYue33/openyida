"""Source-bound monetary arithmetic. Only original table cells are operands.

An equation carries the actual cell coordinates, never an LLM's proposed
answer. A parent equation compares the leaves AND the printed children so
that a carried subtotal error is not counted twice.
"""
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal, localcontext

from document_structure import aligned_units

VERSION = 'table-amounts-v1'
RULE = 'K3 金额、币种及计量单位完整规范'
MAX_EQUATIONS = 300
MAX_CELLS = 6000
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


def anchors(snapshot, structure):
    """Disambiguate identical numbers using editor paths in reading order."""
    units, complete = aligned_units(snapshot, structure)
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
        if len(self.checks) >= MAX_EQUATIONS:
            raise Unclear('equation_budget')
        for cell in [target]+inputs:
            if 'start' not in cell or self.snapshot_body[cell['start']:cell['end']]!=cell['text']:
                raise Unclear('location_unverified')
        source = source_ref(self.snapshot,target)
        location = label(target)
        delta = printed-computed
        key = (target['tableId'],target['row'],target['column'])
        if key in self.projections:
            raise Unclear('ambiguous_target')
        check = dict(operation=op,location=location,unit=unit,printed=fmt(printed),
                     computed=fmt(computed),delta=fmt(delta),target=ref(target),
                     inputs=[ref(x) for x in inputs],status='equal' if not delta else 'difference')
        self.checks.append(check)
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

    def table(self, table, positions, nested, external_note):
        rows=defaultdict(dict)
        grid=table.get('editorColumns')
        if grid=={}:
            positions={}
        for raw in table['cells']:
            cell=dict(raw,tableId=table['tableId'])
            cell['nested']=any(x.startswith(cell['sourcePath']+'/') for x in nested)
            spans=positions.get(label(cell),[])
            if len(spans)==1 and spans[0][2]==cell['text']:
                cell['start'],cell['end']=spans[0][:2]
            cell['column']=(grid or {}).get(cell['sourcePath'],cell['column'])
            if cell['column']:
                rows[cell['row']][cell['column']]=cell
        if not rows:
            return
        h=None
        blocks, group, statements = [], [], []
        context=[]
        caution=bool(external_note or ADJUSTMENT.search(table.get('text','')))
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
                        raise Unclear('adjustment_ambiguous')
                    self.product(h,row,col,context)
                except Unclear as exc:
                    self.defer(row.get(col) or first,exc)
        # No total line means there is no asserted sum to contradict.

    def output(self):
        return dict(version=VERSION,sourceSnapshotSha256=self.snapshot['sha256'],
                    checks=self.checks,details=list(self.details.values()),pending=self.pending)


def reconcile(snapshot, structure):
    ledger=Ledger(snapshot)
    tables=[b for b in structure.get('blocks',[]) if b['type']=='table']
    if not tables:
        return ledger.output()
    if sum(len(t['cells']) for t in tables)>MAX_CELLS:
        ledger.pending.append(dict(reasonCode='table_budget',location='正文表格',tableId='',startRow=1,endRow=0))
        return ledger.output()
    paths={b['sourcePath'] for b in tables}
    positions=anchors(snapshot,structure)
    caution=[b['text'] for b in structure.get('blocks',[]) if b['type']=='paragraph'
             and ADJUSTMENT.search(b['text'])
             and re.search(r'金额|合计|总计|单价|小计|表格|上述|下表|费用|价款|明细',b['text'])]
    with localcontext() as ctx:
        ctx.prec=72
        for table in tables:
            ledger.table(table,positions,paths,caution)
    return ledger.output()


def equation_for(detail, report):
    """Route a pure arithmetic claim to its source-backed equation(s).

    A model may quote a subtotal and its grand total as one allegation.
    Reconciliation, not the number of quoted cells, determines risk count.
    A mixed claim or ambiguous anchor retains independent review.
    """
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
    linked=[h for h in report['checks'] if h['location'] in locations|roots
            or locations.intersection(h.get('carriedFrom',()))]
    # A total may be explained using any of its verified subtotals, including
    # correct ones with no carried error. Prove containment from unique leaf
    # paths, never from the relative proximity of numbers in the document.
    scopes=[(h['operation'],{c['sourcePath'] for c in h['inputs']}) for h in linked
            if h['operation'] in ('subtotal','total')]
    covered={h['location'] for h in linked}
    for h in report['checks']:
        if (h['location'] in covered or h['unit']!=hits[0]['unit']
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
