"""產生農曆表（1979～2056）：每個農曆年的正月初一、各月大小、閏月。
用兩個獨立的程式庫互相比對每一天，兩邊都一致才輸出（只拿來產生/驗證資料，不放進程式裡）。

用法：pip install lunardate LunarCalendar ephem，然後 python make_lunar.py
輸出的清單就是 gk87tool/lunar.py 裡的 _TABLE。想延長年份範圍，改下面的 start、end 和年份判斷，
確認「mismatches: 0」之後再貼回去，並跑 check_lunar.py 和 tests/test_lunar.py。
"""
import datetime
import sys
if len(sys.argv) > 1:
    sys.path.insert(0, sys.argv[1])      # 也可以指定 lunardate / lunarcalendar 所在資料夾
import warnings
warnings.filterwarnings('ignore')
from lunardate import LunarDate
from lunarcalendar import Converter, Solar

start = datetime.date(1979, 1, 28)        # 1979 年正月初一
end = datetime.date(2057, 3, 1)
d = start
prev = None
years = {}
mismatch = 0
MIS = {}
while d < end:
    a = LunarDate.fromSolarDate(d.year, d.month, d.day)
    b = Converter.Solar2Lunar(Solar(d.year, d.month, d.day))
    ka = (a.year, a.month, a.day, bool(a.isLeapMonth))
    kb = (b.year, b.month, b.day, bool(b.isleap))
    if ka != kb:
        mismatch += 1
        MIS.setdefault(d.year, []).append(d)
    y, m, dd, leap = ka
    info = years.setdefault(y, {'start': None, 'months': []})
    if m == 1 and dd == 1 and not leap:
        info['start'] = d
    if dd == 1:
        info['months'].append([m, leap, 0])
    if info['months']:
        info['months'][-1][2] += 1
    d += datetime.timedelta(days=1)
print('days checked, mismatches:', mismatch, file=sys.stderr)
for y, ds in sorted(MIS.items()):
    print('  mismatch year', y, len(ds), ds[0], ds[-1], file=sys.stderr)
out = []
for y in sorted(years):
    if y < 1979 or y > 2056:
        continue
    info = years[y]
    ms = info['months']
    if info['start'] is None or not ms:
        continue
    leap = next((m for m, lp, n in ms if lp), 0)
    bits = ''.join('1' if n == 30 else '0' for m, lp, n in ms)
    assert all(n in (29, 30) for m, lp, n in ms), (y, ms)
    assert len(ms) in (12, 13), (y, len(ms))
    out.append('%d%02d%02d%d%s' % (info['start'].year, info['start'].month, info['start'].day, leap if leap < 10 else 0,
                                   bits) if leap < 10 else None)
    if leap >= 10:
        out[-1] = '%d%02d%02d%s%s' % (info['start'].year, info['start'].month, info['start'].day, 'ABC'[leap - 10], bits)
print(repr(out))
