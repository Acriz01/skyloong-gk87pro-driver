"""檢查 gk87tool/lunar.py 的農曆表（開發用，驅動本身不需要）。

1. 逐日和兩套獨立的程式庫比對（lunardate、LunarCalendar；這兩個只拿來檢查，沒有放進程式裡）
2. 用 ephem 天文計算：每個農曆月的初一，必須是 UTC+8 時區裡「朔」（新月）發生的那一天

用法：
  pip install lunardate LunarCalendar ephem
  python 開發者用/tools/check_lunar.py
（也可以在後面加一個資料夾路徑，從那裡載入這幾個程式庫）
"""
import datetime
import os
import sys
import warnings

warnings.filterwarnings('ignore')
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..'))
if len(sys.argv) > 1:
    sys.path.insert(1, sys.argv[1])

from gk87tool import lunar as L  # noqa
from lunardate import LunarDate  # noqa
from lunarcalendar import Converter, Solar  # noqa
import ephem  # noqa

# 1. 逐日比對
d = L.RANGE_START - datetime.timedelta(days=3)
end = L.RANGE_END + datetime.timedelta(days=3)
days = bad = 0
while d <= end:
    ours = L.to_lunar(d)
    if L.in_range(d):
        a = LunarDate.fromSolarDate(d.year, d.month, d.day)
        b = Converter.Solar2Lunar(Solar(d.year, d.month, d.day))
        ka = (a.year, a.month, a.day, bool(a.isLeapMonth))
        kb = (b.year, b.month, b.day, bool(b.isleap))
        if not (ours == ka == kb):
            bad += 1
            if bad < 10:
                print('不一致', d, ours, ka, kb)
        days += 1
    elif ours is not None:
        bad += 1
        print('範圍外卻有結果', d, ours)
    d += datetime.timedelta(days=1)
print('逐日比對：%d 天，不一致 %d' % (days, bad))

# 2. 天文：初一 = UTC+8 的朔日
starts = []
d = L.RANGE_START
while d <= L.RANGE_END:
    if L.to_lunar(d)[2] == 1:
        starts.append(d)
    d += datetime.timedelta(days=1)
t = ephem.Date(datetime.datetime(L.RANGE_START.year, 1, 1))
moons = []
while True:
    t = ephem.next_new_moon(t)
    dt = ephem.Date(t).datetime() + datetime.timedelta(hours=8)
    if dt.date() > L.RANGE_END:
        break
    if dt.date() >= L.RANGE_START:
        moons.append(dt)
    t = ephem.Date(t + 1)
mdays = [m.date() for m in moons]
near = [m for m in moons if m.hour == 0 and m.minute < 10 or m.hour == 23 and m.minute > 50]
print('朔日 %d 個，初一 %d 個，完全相同：%s' % (len(mdays), len(starts), mdays == starts))
if mdays != starts:
    for a, b in zip(mdays, starts):
        if a != b:
            print('  第一個不同：朔', a, '初一', b)
            break
print('朔的時間離半夜 10 分鐘以內的（天文誤差可能影響判斷）：', [m.strftime('%Y-%m-%d %H:%M') for m in near])
sys.exit(1 if bad or mdays != starts else 0)
