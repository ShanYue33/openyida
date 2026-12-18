import unittest
import text_evidence as t


class ReadableEdits(unittest.TestCase):
    def test_two_words(self):
        desc, advice = t.readable_edit("Affliliate Involvment Letter", "Affiliate Involvement Letter")
        self.assertEqual(advice, "建议修改为“Affiliate Involvement Letter”。")
        self.assertEqual(desc, "“Affliliate”多写了字母 l，应为“Affiliate”；“Involvment”漏写了字母 e，应为“Involvement”。")

    def test_only_one_insert(self):
        desc, advice = t.readable_edit("订单 Attchment.pdf", "订单 Attachment.pdf")
        self.assertIn("漏写了字母 a", desc)
        self.assertIn("Attachment.pdf", advice)

    def test_repeated_word(self):
        desc, advice = t.readable_edit("Adress Adress", "Adress Address")
        self.assertIn("第2个英文词", desc)
        self.assertIn("Adress Address", advice)

    def test_chinese_term(self):
        self.assertEqual(t.readable_edit("请核实金颚。", "请核实金额。", ("金颚","金额"))[1],
                         "将“金颚”改为“金额”。")

    def test_bad_scope(self):
        self.assertEqual(t.readable_edit("经核查，金颚错误。", "经核查，金额错误。", ("金颚","价格"))[1],
                         "将“金颚错误”改为“金额错误”。")

    def test_long_quote(self):
        a = "a"*59
        desc, advice = t.readable_edit(a, a+"b")
        self.assertLessEqual(max(len(desc), len(advice)), 120)
        self.assertIn(a+"b", advice)

    def test_ambiguous_clause(self):
        self.assertEqual(t.readable_edit("核队，核队。", "核队，核对。")[1], "建议修改为“核队，核对。”。")

    def test_word_split(self):
        desc, advice = t.readable_edit("Reviewthe file", "Review the file")
        self.assertIn("Review the file", advice)
        self.assertNotIn("漏写了字母", desc)
