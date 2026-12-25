import unittest
from unittest.mock import patch
import document_quality as q
import review_core as c


class SummaryDateWhitespaceTests(unittest.TestCase):
    def test_chinese_date_horizontal_spaces(self):
        for space in (' ', '  ', '\t', '\u3000', '\u00a0', '\u202f'):
            with self.subTest(space=repr(space)):
                text=space.join(('2026','年','10','月','16','日'))
                self.assertEqual(q.date_facts(text),[{'year':2026,'month':10,'day':16,'valid':True}])

    def test_qs2109_real_date_pattern(self):
        body='对于 2026 年 10 月 16 日前的出差办理报销。自 2026 年 10 月 17 日起专项审批。'
        self.assertEqual(q.validate_summary('2026年10月16日前的出差办理报销，10月17日起专项审批。','国外差旅请示',body),[])

    def test_qs2102_real_service_period(self):
        body='服务期限：2027 年 6 月起至 2030 年 5 月。'
        self.assertEqual(q.validate_summary('服务期为2027年6月至2030年5月。','续签请示',body),[])

    def test_iso_separator_spaces(self):
        for separator in ('-', '/', '.'):
            with self.subTest(separator=separator):
                self.assertEqual(q.validate_summary('2026年10月21日前完成付款。','续签请示','2026 '+separator+' 10 '+separator+' 21前付款'),[])

    def test_summary_itself_can_have_spaces(self):
        self.assertEqual(q.validate_summary('2026 年 10 月 16 日前报销。','请示','2026年10月16日前报销。'),[])

    def test_unsupported_day_still_rejected(self):
        self.assertEqual(q.validate_summary('2026年10月18日前报销。','请示','2026 年 10 月 16 日前报销。'),['unsupported_summary_date'])

    def test_unsupported_year_still_rejected(self):
        self.assertEqual(q.validate_summary('2031年5月服务结束。','请示','2030 年 5 月服务结束。'),['unsupported_summary_date'])

    def test_invalid_dates_still_rejected(self):
        for date in ('2026 年 71 月','2026 年 2 月 29 日','2026 年 4 月 31 日'):
            with self.subTest(date=date):
                self.assertEqual(q.validate_summary(date,'请示',date),['invalid_summary_date'])

    def test_leap_day_preserved(self):
        self.assertEqual(q.validate_summary('2028年2月29日完成。','请示','2028 年 2 月 29 日完成。'),[])

    def test_monthly_subject_period_guard_preserved(self):
        title='2026 年 9 月工作通报'
        body='2026 年 9 月工作安排，2026 年 10 月 12 日前提交。'
        self.assertEqual(q.validate_summary('2026年10月12日前提交。',title,body,body),['subject_period_missing'])
        self.assertEqual(q.validate_summary('2026年9月工作安排，10月12日前提交。',title,body,body),[])
        self.assertEqual(q.validate_summary('2026年9月工作安排。',title,'2026 年 8 月工作安排','2026 年 8 月工作安排'),['source_period_conflict'])

    def test_no_merge_of_digits(self):
        for source in ('2026 年 1 0 月 16 日','2026 - 1 0 - 16'):
            with self.subTest(source=source):
                self.assertNotIn({'year':2026,'month':10,'day':16,'valid':True},q.date_facts(source))

    def test_no_date_crossing_line_boundaries(self):
        for line in ('\n','\r\n','\v','\f','\x85','\u2028','\u2029'):
            with self.subTest(line=repr(line)):
                self.assertNotIn({'year':2026,'month':10,'day':16,'valid':True},q.date_facts('2026'+line+'年 10 月 16 日'))
                self.assertNotIn({'year':2026,'month':10,'day':16,'valid':True},q.date_facts('2026 年 10 月'+line+'16 日'))

    def test_valid_candidate_does_not_retry(self):
        p={'documentTitle':'差旅请示','bodyText':'2026 年 10 月 16 日前报销。'}
        parsed={'documentSummary':'2026年10月16日前报销。'}
        with patch.object(c,'call_dingtalk_ai',side_effect=AssertionError('Unexpected retry')):
            c.ensure_document_summary(p,parsed)
            c.apply_generated_document_summary(p,parsed)
        self.assertEqual(p['_summaryStatus'],'current')

    def test_retry_uses_fixed_validator(self):
        p={'documentTitle':'续签请示','bodyText':'服务期限：2027 年 6 月起至 2030 年 5 月。'}
        parsed={'documentSummary':''}
        with patch.object(c,'call_dingtalk_ai',return_value='{"documentSummary":"服务期为2027年6月至2030年5月。"}') as call:
            c.ensure_document_summary(p,parsed)
            c.apply_generated_document_summary(p,parsed)
        self.assertEqual(call.call_count,1)
        self.assertEqual(p['_summaryStatus'],'current')


if __name__=='__main__':
    unittest.main()
