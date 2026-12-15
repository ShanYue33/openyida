import unittest

from document_structure import aligned_units, parse_blocks


def plain(value):
    from document_structure import decode_tree, text_of
    return text_of(decode_tree(value))


class SharedStructureV208(unittest.TestCase):
    def test_nested_table_units_do_not_cross_cells(self):
        inner = ['table', {}, ['tr', {}, ['td', {}, '长'], ['td', {}, '确认']]]
        outer = ['table', {}, ['tr', {}, ['td', {}, '工程部部', inner], ['td', {}, '门长']]]
        source = ['root', {}, outer]
        structure = parse_blocks(source, plain)
        self.assertTrue(structure['complete'])
        self.assertEqual(structure['tableCount'], 2)
        body = plain(source)
        units, complete = aligned_units({'records': [{'kind': 'body', 'text': body}]}, structure)
        self.assertTrue(complete)
        self.assertNotIn('工程部部长', [u[2] for u in units])
        self.assertIn('工程部部', [u[2] for u in units])

    def test_long_row_span_uses_actual_row_count(self):
        rows = [['tr', {}, ['td', {'rowSpan': 137}, '项目'], ['td', {}, '说明']]]
        rows += [['tr', {}, ['td', {}, '内容']] for _ in range(136)]
        structure = parse_blocks(['root', {}, ['table', {}, *rows]], plain)
        self.assertTrue(structure['complete'])
        self.assertTrue(structure['tableLocationsVerified'])
        rows.pop()
        structure = parse_blocks(['root', {}, ['table', {}, *rows]], plain)
        self.assertFalse(structure['complete'])


if __name__ == '__main__':
    unittest.main()
