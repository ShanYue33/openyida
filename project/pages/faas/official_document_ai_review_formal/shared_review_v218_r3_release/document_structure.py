"""Source-backed document blocks; no model calls or external dependencies.

Coordinates are one-based. sourcePath points into the decoded editor tree (or
HTML DOM), not an invented character offset into the original transport string.
Table roles are conservative candidates, never inferred from alignment alone.
"""
import html
import json
import re
from collections import Counter
from html.parser import HTMLParser


def whitespace_index(text):
    """Fold whitespace for alignment only, retaining exact source spans."""
    chars, spans = [], []
    for match in re.finditer(r'\s+|\S', text):
        chars.append(' ' if match.group().isspace() else match.group())
        spans.append((match.start(), match.end()))
    return ''.join(chars), spans


def aligned_units(snapshot, structure, distinct_cell_segments=False):
    """Map every block in source order; never search cells across skipped prose.

    Returned slices use original offsets. Non-whitespace gaps or missing blocks
    make the mapping incomplete, so callers cannot infer pairs from fragments.
    """
    complete = bool(snapshot.get('complete', True) and structure.get('complete', True))
    out = []
    for record in snapshot['records']:
        text = record['text']
        if record['kind'] != 'body':
            out.append((record, 0, text, ''))
            continue
        if not complete:
            continue
        normalized, spans = whitespace_index(text)
        cursor = 0
        units = structure.get('positionUnits')
        if units is not None:
            # Both representations are produced together. A stale or altered
            # paragraph map must fail closed instead of silently using units
            # from an earlier rich-text revision.
            paragraphs = [b.get('text') or '' for b in structure.get('blocks', [])
                          if b.get('type') == 'paragraph']
            prose_units = [u.get('text') or '' for u in units if not u.get('label')]
            if whitespace_index(' '.join(paragraphs))[0].strip() != whitespace_index(' '.join(prose_units))[0].strip():
                complete = False
        if units is None:
            units = []
            for block in structure.get('blocks', []):
                if block.get('type') == 'table':
                    units.extend(dict(text=cell.get('text') or '', label='正文表格{}第{}行第{}列'.format(
                        block.get('tableId'), cell.get('row'), cell.get('column')))
                        for cell in block.get('cells', []))
                else:
                    units.append(dict(text=block.get('text') or '', label=''))
        totals = Counter(u.get('label') for u in units if u.get('label') and str(u.get('text') or '').strip())
        seen = Counter()
        for part in units:
                needle = whitespace_index(part.get('text') or '')[0].strip()
                if not needle:
                    continue
                at = normalized.find(needle, cursor)
                if at < 0 or normalized[cursor:at].strip():
                    complete = False
                    continue
                end = at + len(needle)
                first, last = spans[at][0], spans[end-1][1]
                label = part.get('label') or ''
                if label.startswith('正文表格单元格'):
                    path = label[len('正文表格单元格'):]
                    label = next((
                        '正文表格{}第{}行第{}列'.format(block['tableId'], cell['row'], cell['column'])
                        for block in structure.get('blocks', []) if block.get('type') == 'table'
                        for cell in block.get('cells', []) if cell.get('sourcePath') == path
                    ), label)
                if distinct_cell_segments and totals[part['label']] > 1:
                    seen[part['label']] += 1
                    label += '第{}段'.format(seen[part['label']])
                out.append((record, first, text[first:last], label))
                cursor = end
        if normalized[cursor:].strip():
            complete = False
    return out, complete


TABLES = {"table"}
ROWS = {"tr", "table-row"}
CELLS = {"td", "th", "tc", "table-cell", "custom-cell", "table-header"}
BLOCKS = {"p", "paragraph", "div", "li", "list-item", "blockquote",
          "heading", "header", "h1", "h2", "h3", "h4", "h5", "h6"}
BUSINESS_LABEL = re.compile(
    r"责任部门|负责部门|牵头部门|配合部门|责任人|负责人|经办人|联系人|"
    r"完成时间|完成日期|计划时间|计划日期|截止时间|截止日期|执行时间|"
    r"开始时间|结束时间|工作任务|任务名称|工作内容|参会人员|参会名单|"
    r"人员名单|值班安排|任务安排|进度安排|责任分工|签到|单价|数量|金额|预算"
)
SIGNATURE_LABEL = re.compile(r"^(?:落款|署名|发文单位|发文部门|成文日期|签署人|签署日期)\s*[:：]?\s*")


def clean(value):
    return re.sub(r"[ \t\f\v]+", " ", str(value or "")).strip()


def node(tag="", attrs=None, children=None, path="$", complete=True):
    return {"tag": tag.lower(), "attrs": attrs or {}, "children": children or [],
            "path": path, "complete": complete}


class _HTMLTree(HTMLParser):
    def __init__(self, path="$"):
        super().__init__(convert_charrefs=True)
        self.root = node("root", path=path)
        self.stack = [self.root]
        self.valid = True

    def handle_starttag(self, tag, attrs):
        parent = self.stack[-1]
        child = node(tag, dict(attrs), path=parent["path"] + "/" + str(len(parent["children"])))
        parent["children"].append(child)
        if tag not in {"br", "hr", "img", "input", "meta", "link", "wbr", "col"}:
            self.stack.append(child)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self.stack[-1]["tag"] == tag:
            self.stack.pop()

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i]["tag"] == tag:
                if i != len(self.stack) - 1:
                    self.valid = False
                del self.stack[i:]
                return
        self.valid = False

    def handle_data(self, data):
        self.stack[-1]["children"].append(data)


def decode_text(value):
    """Decode transport entities without interpreting authored text as markup."""
    for _ in range(2):
        decoded = html.unescape(value)
        if decoded == value:
            break
        value = decoded
    return value


HTML_MARKUP = re.compile(r'<\s*/?\s*(?:table|thead|tbody|tfoot|tr|td|th|caption|col|colgroup|'
                         r'p|div|span|h[1-6]|br|hr|ul|ol|li|blockquote|strong|b|em|i|u|s|a|'
                         r'pre|code|img|picture|figure|figcaption|section|article|html|body)\b',re.I)


def markup_input(value):
    """Detect the transport's HTML layer before decoding text inside tags."""
    for _ in range(3):
        if HTML_MARKUP.search(value):
            return value
        decoded=html.unescape(value)
        if decoded==value:
            break
        value=decoded
    return None


def decode_tree(value, path="$", depth=0, literal=False):
    if depth > 80:
        raise ValueError("editor tree exceeds supported depth")
    if isinstance(value, str):
        decoded = decode_text(value)
        if literal:
            return decoded
        stripped = decoded.strip()
        if value.strip().startswith(("[", "{")) or stripped.startswith(("[", "{")):
            try:
                try:
                    parsed = json.loads(value.strip())
                except ValueError:
                    parsed = json.loads(stripped)
                return decode_tree(parsed, path, depth + 1)
            except (ValueError, TypeError):
                # A truncated tree cannot prove whether text was in a cell.
                return node("unparsed", children=[decoded], path=path, complete=False)
        markup = markup_input(value)
        if markup is not None:
            parser = _HTMLTree(path)
            parser.feed(markup)
            parser.close()
            parser.root["complete"] = parser.valid and len(parser.stack) == 1
            return parser.root
        return decoded
    if isinstance(value, list):
        if len(value) >= 2 and isinstance(value[0], str) and isinstance(value[1], dict):
            return node(value[0], value[1],
                        [decode_tree(v, path + "/" + str(i), depth + 1, literal=isinstance(v, str))
                         for i, v in enumerate(value[2:], 2)], path)
        return node("root", children=[decode_tree(v, path + "/" + str(i), depth + 1)
                                      for i, v in enumerate(value)], path=path)
    if isinstance(value, dict):
        tag = str(value.get("type") or value.get("name") or "")
        attrs = dict(value.get("attrs") or value.get("attributes") or {})
        for key in ("rowSpan", "colSpan", "rowspan", "colspan", "style"):
            if key in value:
                attrs[key] = value[key]
        children = []
        for key in ("text", "insert"):
            if isinstance(value.get(key), str):
                children.append(decode_text(value[key]))
        for key in ("children", "content", "items", "nodes", "ops", "blocks"):
            if value.get(key) is not None:
                children.append(decode_tree(value[key], path + "/" + key, depth + 1))
        return node(tag, attrs, children, path)
    return str(value) if isinstance(value, (int, float)) else ""


def text_of(item):
    if isinstance(item, str):
        return item
    if item["tag"] in {"script", "style"}:
        return ""
    if item["tag"] == "br":
        return "\n"
    result = "".join(text_of(child) for child in item["children"])
    return result + ("\n" if item["tag"] in BLOCKS | ROWS else "")


def text_without_nested_tables(item):
    """Text authored in this table or cell, excluding child table content."""
    if isinstance(item, str):
        return item
    if item['tag'] in TABLES and item.get('_nested_for_text'):
        return ''
    if item['tag'] in {'script', 'style'}:
        return ''
    if item['tag'] == 'br':
        return '\n'
    pieces = []
    for child in item['children']:
        if isinstance(child, dict) and child['tag'] in TABLES:
            continue
        pieces.append(text_without_nested_tables(child))
    return ''.join(pieces) + ('\n' if item['tag'] in BLOCKS | ROWS else '')


def position_units(tree):
    """One ordered map for prose and cell text, including nested tables.

    A cell boundary always flushes the unit, so no repeated-text candidate can
    be synthesized by joining neighboring cells or an outer and inner table.
    """
    units, pending = [], []
    label = ''
    def flush():
        value = ''.join(pending)
        pending.clear()
        for line in value.replace('\r\n', '\n').replace('\r', '\n').split('\n'):
            if line.strip():
                units.append({'text': line, 'label': label})
    def walk(item, depth=0):
        nonlocal label
        if depth > 80:
            raise ValueError('document nesting exceeds supported depth')
        if isinstance(item, str):
            pending.append(item)
            return
        tag = item['tag']
        if tag in {'script', 'style'}:
            return
        boundary = tag in BLOCKS | CELLS | ROWS | TABLES
        if boundary:
            flush()
        old_label = label
        if tag in CELLS:
            label = '正文表格单元格' + item['path']
        if tag == 'br':
            pending.append('\n')
        for child in item['children']:
            walk(child, depth + 1)
        if boundary:
            flush()
        label = old_label
    walk(tree)
    flush()
    return units


def descendants(item, tags, stop_at=frozenset()):
    if isinstance(item, str):
        return
    for child in item["children"]:
        if isinstance(child, str):
            continue
        if child["tag"] in tags:
            yield child
        elif child["tag"] not in stop_at:
            yield from descendants(child, tags, stop_at)


MAX_TABLE_ROWS = 2000
MAX_TABLE_COLUMNS = 256
MAX_TABLE_CELLS = 50000


def _span(attrs, name):
    value = attrs.get(name, attrs.get(name.lower(), 1))
    if str(value or "1").isdigit() and 1 <= int(value or 1) <= MAX_TABLE_ROWS:
        return int(value or 1), True
    return 1, False


def editor_columns(item, rows):
    """Validate a dense editor grid before interpreting hidden merge slots.

    HTML omits covered cells. The Yida editor may emit one node per column,
    even under a merge. Keep legacy paths and coordinates for replay hashes;
    expose the physical grid separately, keyed by the same node paths.
    """
    widths = item['attrs'].get('colsWidth')
    if not isinstance(widths,list) or not widths:
        return None
    grid = [list(descendants(row,CELLS,TABLES | ROWS)) for row in rows]
    if not any(c['attrs'].get('hidden') is True for row in grid for c in row):
        return None
    width = len(widths)
    if (width>MAX_TABLE_COLUMNS or len(rows)*width>MAX_TABLE_CELLS
            or any(len(row)!=width for row in grid)):
        return {}
    covered, columns = set(), {}
    for r,row in enumerate(grid,1):
        for col,cell in enumerate(row,1):
            if cell['attrs'].get('hidden') is True:
                if (r,col) not in covered or text_of(cell).strip():
                    return {}
                columns[cell['path']] = 0
                continue
            rs, valid_r = _span(cell['attrs'],'rowSpan')
            cs, valid_c = _span(cell['attrs'],'colSpan')
            if not valid_r or not valid_c or r+rs-1>len(rows) or col+cs-1>width:
                return {}
            for i in range(r,r+rs):
                for j in range(col,col+cs):
                    if (i,j) in covered:
                        return {}
                    covered.add((i,j))
            columns[cell['path']] = col
    return columns


def table_block(item, number):
    rows = list(descendants(item, ROWS, TABLES))
    cells = []
    occupied = {}
    complete = bool(rows) and len(rows) <= MAX_TABLE_ROWS
    for row_index, row in enumerate(rows, 1):
        col = 1
        for source in descendants(row, CELLS, TABLES | ROWS):
            while (row_index, col) in occupied:
                col += 1
            rs, valid_rs = _span(source["attrs"], "rowSpan")
            cs, valid_cs = _span(source["attrs"], "colSpan")
            complete = (complete and valid_rs and valid_cs
                        and row_index + rs - 1 <= len(rows)
                        and col + cs - 1 <= MAX_TABLE_COLUMNS
                        and len(cells) < MAX_TABLE_CELLS)
            if len(occupied) + rs * cs > MAX_TABLE_CELLS:
                complete = False
                rs = cs = 1
            cell = {"row": row_index, "column": col, "rowSpan": rs, "colSpan": cs,
                    "text": text_without_nested_tables(source).strip(), "sourcePath": source["path"],
                    "isHeader": source["tag"] in {"th", "table-header"}, "headers": []}
            cells.append(cell)
            for r in range(row_index, row_index + rs):
                for c in range(col, col + cs):
                    if (r, c) in occupied:
                        complete = False
                    occupied[r, c] = cell
            col += cs
    # td headers are accepted only when labels establish a business schema.
    header_rows = set()
    for r in range(1, min(len(rows), 3) + 1):
        row_cells = [c for c in cells if c["row"] == r]
        if row_cells and (all(c["isHeader"] for c in row_cells)
                          or sum(bool(BUSINESS_LABEL.search(c["text"])) for c in row_cells) >= 2):
            header_rows.add(r)
        else:
            break
    for cell in cells:
        cell["isHeader"] = cell["isHeader"] or cell["row"] in header_rows
        for h in cells:
            overlaps = (h["column"] < cell["column"] + cell["colSpan"]
                        and cell["column"] < h["column"] + h["colSpan"])
            if h["isHeader"] and h["row"] < cell["row"] and overlaps and h["text"]:
                cell["headers"].append(h["text"])
    text = text_without_nested_tables(item).strip()
    business = any(BUSINESS_LABEL.search(c["text"]) for c in cells)
    layout_attrs = [item["attrs"]] + [c["attrs"] for r in rows for c in descendants(r, CELLS, TABLES | ROWS)]
    layout_hint = False
    for attrs in layout_attrs:
        style = attrs.get("style") or ""
        if isinstance(style, dict):
            style = ";".join("{}:{}".format(k, v) for k, v in style.items())
        if (str(attrs.get("border", "")) == "0" or attrs.get("align") == "right"
                or re.search(r"(?:border(?:-width)?|borderWidth)\s*:\s*(?:0(?:px)?|none)(?:\s|;|$)|text(?:-align|Align)\s*:\s*right", str(style), re.I)):
            layout_hint = True
    grid = editor_columns(item,rows)
    return {**({'editorColumns':grid} if grid is not None else {}),
            "type": "table", "tableId": "T{}".format(number), "sourcePath": item["path"],
            "cells": cells, "text": text, "complete": complete,
            "role": "business" if business else "unknown", "rowCount": len(rows),
            "signatureLayoutHint": layout_hint}


def text_coverage_known(item):
    """A valid grid alone cannot prove the absence of text in a document.

    A media node or an undecoded leaf can carry content outside the text
    layer. Keep this separate from table geometry and ordinary text scans.
    """
    if isinstance(item, str):
        return True
    tag = item["tag"]
    if not item["complete"] or tag in {
        "img", "image", "picture", "svg", "canvas", "object", "embed", "iframe",
        "video", "audio", "drawing", "attachment", "file", "formula",
    }:
        return False
    if not item["children"] and tag not in (
            BLOCKS | ROWS | CELLS | TABLES |
            {"root", "span", "br", "hr", "col", "colgroup", "wbr", "text", "leaf"}):
        return False
    return all(text_coverage_known(child) for child in item["children"])


def parse_blocks(value, fallback):
    """Preserve source structure; unknown/truncated inputs never prove a signature."""
    try:
        tree = decode_tree(value)
        blocks = []
        pending = []
        pending_path = "$"
        table_count = 0
        has_nested_tables = False
        complete = True

        def flush():
            text = "".join(pending)
            pending.clear()
            for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
                if line.strip():
                    blocks.append({"type": "paragraph", "text": clean(line), "sourcePath": pending_path})

        def walk(item, depth=0):
            nonlocal table_count, has_nested_tables, complete, pending_path
            if depth > 80:
                raise ValueError("document nesting exceeds supported depth")
            if isinstance(item, str):
                pending.append(item)
                return
            complete = complete and item["complete"]
            tag = item["tag"]
            if tag in {"script", "style"}:
                return
            if tag in TABLES:
                flush()
                table_count += 1
                block = table_block(item, table_count)
                blocks.append(block)
                complete = complete and block["complete"]
                nested_tables = list(descendants(item, TABLES))
                has_nested_tables = has_nested_tables or bool(nested_tables)
                for nested in nested_tables:
                    table_count += 1
                    nested_block = table_block(nested, table_count)
                    blocks.append(nested_block)
                    complete = complete and nested_block['complete']
                return
            if tag in BLOCKS:
                flush()
                pending_path = item["path"]
            if tag == "br":
                pending.append("\n")
            for child in item["children"]:
                walk(child, depth + 1)
            if tag in BLOCKS:
                flush()

        walk(tree)
        flush()
        if not complete:
            # Keep recoverable content, but do not use broken boundaries for F2.
            if not table_count:
                blocks = [{"type": "paragraph", "text": x, "sourcePath": "$"}
                          for x in fallback(value).splitlines() if x.strip()]
        for i, block in enumerate(blocks, 1):
            block["blockId"] = "B{}".format(i)
        return {"schemaVersion": "1.0", "blocks": blocks, "positionUnits": position_units(tree),
                "tableLocationsVerified": complete and bool(table_count), "complete": complete,
                "tableTextComplete": bool(table_count) and complete and text_coverage_known(tree)
                    and all(b.get("editorColumns") != {} for b in blocks),
                "tableCount": table_count, "hasNestedTables": has_nested_tables}
    except (ValueError, TypeError, RecursionError):
        return {"schemaVersion": "1.0", "blocks": [{"type": "paragraph", "text": fallback(value),
                "sourcePath": "$"}], "complete": False, "tableCount": 0}


def signature_group(values, is_signature, is_date):
    """A name/date shape alone is not sufficient evidence of signing intent."""
    raw = [clean(x) for x in values if clean(x)]
    if not raw or any(BUSINESS_LABEL.search(x) for x in raw):
        return False
    explicit = any(SIGNATURE_LABEL.match(x) for x in raw)
    stripped = [SIGNATURE_LABEL.sub("", x).strip() for x in raw]
    stripped = [x for x in stripped if x]
    if not stripped or not all(is_signature(x) for x in stripped):
        return False
    return explicit or (any(is_date(x) for x in stripped) and any(not is_date(x) for x in stripped))


def business_heading(value):
    text = clean(value)
    return len(text) <= 60 and not re.search(r"[。；;，,！？!?]", text) and bool(BUSINESS_LABEL.search(text))


def structured_body(structure):
    """A data-only view for both short and chunked AI input (no new rule prompt)."""
    if structure.get('hasNestedTables') and structure.get('complete'):
        labels = {cell['sourcePath']: '表{} 行{} 列{}'.format(
            block['tableId'], cell['row'], cell['column'])
            for block in structure['blocks'] if block['type'] == 'table'
            for cell in block['cells']}
        ordered = []
        for unit in structure.get('positionUnits', []):
            value = unit['text']
            path = str(unit.get('label') or '').removeprefix('正文表格单元格')
            prefix = labels.get(path)
            if not prefix:
                ordered.append(value)
            else:
                for offset in range(0, len(value), 200):
                    ordered.append('[{} 字符{}] {}'.format(prefix, offset,
                        json.dumps(value[offset:offset+200], ensure_ascii=False)))
        return '\n'.join(ordered)
    lines = []
    for block in structure["blocks"]:
        if block["type"] != "table":
            lines.append(block["text"])
            continue
        # Row arrays remove repeated labels without deleting authored cells.
        if not block["complete"] or not structure.get('complete', True):
            lines.append("[表格{}，结构不完整]\n{}".format(block["tableId"], block["text"]))
            continue
        rows = {}
        for cell in block["cells"]:
            rows.setdefault(cell["row"], []).append(cell)
        for row, cells in rows.items():
            values, first, next_col = [], 1, 1
            def flush():
                if values:
                    lines.append("[表{} 行{} 起列{}] ".format(block["tableId"], row, first)
                                 + json.dumps(values, ensure_ascii=False, separators=(',', ':')))
            for cell in cells:
                # Very long cells are independently labelled; their text is never truncated.
                if len(cell['text']) > 200:
                    flush(); values = []
                    for offset in range(0, len(cell['text']), 200):
                        lines.append('[表{} 行{} 列{} 跨{}行{}列 字符{}] {}'.format(
                            block['tableId'], row, cell['column'], cell['rowSpan'], cell['colSpan'],
                            offset, json.dumps(cell['text'][offset:offset+200], ensure_ascii=False)))
                    next_col = cell['column'] + cell['colSpan']
                    continue
                value = cell['text']
                if cell['rowSpan'] != 1 or cell['colSpan'] != 1:
                    value = {'text': value, 'rowSpan': cell['rowSpan'], 'colSpan': cell['colSpan']}
                if not values:
                    first = next_col = cell['column']
                values.extend([None] * (cell['column'] - next_col))
                values.append(value)
                next_col = cell['column'] + 1
                if len(json.dumps(values, ensure_ascii=False)) >= 240:
                    flush(); values = []
            flush()
    return "\n".join(lines)


def table_context(structure, body):
    """Repeat the relevant header dictionary in each model call, outside source evidence."""
    tables = []
    for block in structure['blocks']:
        if block['type'] != 'table' or '[表'+block['tableId']+' ' not in body:
            continue
        headers = [{'row': c['row'], 'column': c['column'], 'rowSpan': c['rowSpan'],
                    'colSpan': c['colSpan'], 'text': c['text']}
                   for c in block.get('cells', []) if c['isHeader']]
        tables.append({'table': block['tableId'], 'headers': headers})
    if not tables:
        return ''
    return ('表格定位说明（结构信息，不是正文）：行数组从起列按列顺序排列，null为已被合并单元格占用的位置；'
            '对象保留跨行跨列，字符标号表示同一长单元格的连续片段。表头按列交叠关联。\n'
            + json.dumps(tables, ensure_ascii=False, separators=(',', ':')))
