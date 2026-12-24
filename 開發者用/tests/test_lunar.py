"""農曆換算的測試（固定日期；完整逐日比對在 開發者用/tools/check_lunar.py）。"""
import datetime
import os
import sys
import unittest

from _paths import HERE, APP, DATA  # noqa: E402  程式資料夾、測試資料的位置（見 _paths.py）

from gk87tool import lunar as L  # noqa

D = datetime.date


class LunarTests(unittest.TestCase):
    def test_known_dates(self):
        cases = {
            D(2026, 2, 17): (2026, 1, 1, False),     # 2026 春節
            D(2026, 2, 16): (2025, 12, 29, False),   # 2026 的除夕是臘月廿九（那年臘月是小月）
            D(2026, 6, 19): (2026, 5, 5, False),     # 端午
            D(2026, 9, 25): (2026, 8, 15, False),    # 中秋
            D(2025, 7, 25): (2025, 6, 1, True),      # 閏六月初一
            D(2033, 12, 22): (2033, 11, 1, True),    # 閏十一月（冬月）
            D(2024, 2, 10): (2024, 1, 1, False),
            D(2000, 1, 1): (1999, 11, 25, False),
            D(1979, 1, 28): (1979, 1, 1, False),     # 支援範圍的第一天
            D(2057, 2, 3): (2056, 12, 30, False),    # 支援範圍的最後一天
        }
        for day, want in cases.items():
            self.assertEqual(L.to_lunar(day), want, day)

    def test_out_of_range(self):
        self.assertIsNone(L.to_lunar(D(1979, 1, 27)))
        self.assertIsNone(L.to_lunar(D(2057, 2, 4)))
        self.assertIsNone(L.cell_text(D(1900, 1, 1)))
        self.assertIsNone(L.describe(D(2100, 1, 1)))

    def test_continuous(self):
        # 每天往後一天，農曆也要剛好往後一天（或換到下個月的初一）
        d = L.RANGE_START
        prev = L.to_lunar(d)
        n = 0
        while d < L.RANGE_END:
            d += datetime.timedelta(days=1)
            cur = L.to_lunar(d)
            if cur[2] == 1:
                self.assertIn(prev[2], (29, 30), d)
                n += 1
            else:
                self.assertEqual(cur[:2] + (cur[3],), prev[:2] + (prev[3],), d)
                self.assertEqual(cur[2], prev[2] + 1, d)
            prev = cur
        self.assertEqual(n, 964)                 # 965 個月的起點，扣掉第一天

    def test_names(self):
        self.assertEqual([L.day_name(i) for i in (1, 10, 11, 19, 20, 21, 29, 30)],
                         ['初一', '初十', '十一', '十九', '二十', '廿一', '廿九', '三十'])
        self.assertEqual(L.month_name(1), '正月')
        self.assertEqual(L.month_name(12), '臘月')
        self.assertEqual(L.month_name(6, True), '閏六月')
        self.assertEqual(L.month_name(11, plain=True), '十一月')
        self.assertEqual((L.ganzhi(2026), L.zodiac(2026)), ('丙午', '馬'))
        self.assertEqual((L.ganzhi(1984), L.zodiac(1984)), ('甲子', '鼠'))
        self.assertEqual(L.cell_text(D(2026, 2, 17)), ('春節', True))      # 節日優先
        self.assertEqual(L.cell_text(D(2026, 3, 19)), ('二月', True))      # 初一顯示月份
        self.assertEqual(L.cell_text(D(2025, 7, 25)), ('閏六月', True))
        self.assertEqual(L.cell_text(D(2026, 10, 26)), ('十七', False))
        self.assertEqual(L.describe(D(2026, 10, 26)), '丙午年（馬）九月十七')

    def test_festivals(self):
        want = {D(2026, 2, 16): '除夕', D(2026, 2, 17): '春節', D(2026, 3, 3): '元宵', D(2026, 6, 19): '端午',
                D(2026, 8, 19): '七夕', D(2026, 8, 27): '中元', D(2026, 9, 25): '中秋', D(2026, 10, 18): '重陽',
                D(2057, 2, 3): '除夕'}
        for day, name in want.items():
            self.assertEqual(L.festival(day), name, day)
        self.assertIsNone(L.festival(D(2026, 10, 26)))
        self.assertIsNone(L.festival(D(1900, 1, 1)))
        # 閏五月初五不是端午
        d = L.RANGE_START
        leap5 = None
        while d <= L.RANGE_END:
            if L.to_lunar(d)[1:] == (5, 5, True):
                leap5 = d
                break
            d += datetime.timedelta(days=1)
        self.assertIsNotNone(leap5)
        self.assertIsNone(L.festival(leap5))
        # 每年剛好一個除夕、一個春節
        n = {'除夕': 0, '春節': 0}
        d = L.RANGE_START
        while d <= L.RANGE_END:
            f = L.festival(d)
            if f in n:
                n[f] += 1
            d += datetime.timedelta(days=1)
        self.assertEqual(n, {'除夕': 78, '春節': 78})

    def test_table_helpers(self):
        self.assertEqual(L.leap_month(2025), 6)
        self.assertEqual(L.leap_month(2026), 0)
        self.assertEqual(L.leap_month(2033), 11)
        self.assertEqual(L.month_length(2025, 12), 29)
        self.assertEqual(L.new_year(2027), D(2027, 2, 6))
        self.assertIsNone(L.leap_month(1900))


if __name__ == '__main__':
    unittest.main(verbosity=2)
