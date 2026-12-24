"""農曆換算（只支援 1979～2056 年），給螢幕的月曆卡片用。

資料怎麼來的：用兩套各自獨立的農曆程式庫逐日比對（兩邊完全一致才收錄），
再用天文計算（每個月初一＝東經 120 度標準時間 UTC+8 的朔日）檢查每個月的起點。
超出 1979～2056 年的日期一律回傳 None，月曆上就不顯示農曆，不會亂寫。

表格格式：每個農曆年一串文字
  前 8 碼＝這年正月初一的國曆日期（YYYYMMDD）
  第 9 碼＝閏幾月（0＝沒有閏月；A、B、C 分別代表閏十、十一、十二月）
  後面每一碼代表一個月（依序排列，閏月緊接在同名的月份後面）：1＝大月 30 天，0＝小月 29 天
"""
import datetime
from .i18n import _t

FIRST_YEAR = 1979
LAST_YEAR = 2056
# 想延長範圍：用 devtools 的比對程式產生新的表格，並確認兩套資料逐日一致後再加進來。
# 1978 年以前、2057 年以後兩套程式庫有分歧，所以沒有收錄。

_TABLE = (
    '1979012861001011011010', '198002160100101011011', '198102050010010011011', '1982012541010010010111',
    '198302130101001001011', '19840202A1011001001011', '198502200011010100101', '198602090011011010100',
    '1987012961010110110100', '198802170101010110110', '198902060100101010111', '1990012750100100101111',
    '199102150010010010111', '199202040011001001011', '1993012330110101001010', '199402100111010100101',
    '1995013180110101100101', '199602190010110101100', '199702070101010110110', '1998012851001001101101',
    '199902160100100101110', '200002050110010010110', '2001012441101010010101', '200202120110101001010',
    '200302010110110100101', '2004012220101101010101', '200502090010101101010', '2006012971010101011011',
    '200702180001001011101', '200802070100100101101', '2009012651100100101011', '201002140101010010101',
    '201102030101101001010', '2012012341011010101010', '201302100101011010101', '2014013190101010110101',
    '201502190010010111010', '201602080101001011011', '2017012860101001010111', '201802160010100101011',
    '201902050101010010011', '2020012540111010010101', '202102120011010101010', '202202010101011010101',
    '2023012220100110110101', '202402100010010110110', '2025012961010010101110', '202602170101001001110',
    '202702060110100100110', '2028012651110100100110', '202902130110101010011', '203002030010110101010',
    '2031012330110101101010', '203202110100101101101', '20330131B0100101011101', '203402190010010101101',
    '203502080101001001101', '2036012861101001001011', '203702150110100100101', '203802040110101010010',
    '2039012451101101010100', '204002120101101011010', '204102010010101101101', '2042012220100101011011',
    '204302100010010011011', '2044013071010010010111', '204502170101001001011', '204602060101010100101',
    '2047012651011010100101', '204802140011011010010', '204902020101011011010', '2050012330101010110110',
    '205102110100100110111', '2052020180100100101111', '205302190010010010111', '205402080011001001011',
    '2055012860110101001010', '205602150111010100101',
)

MONTH_NAMES = (_t('正月'), _t('二月'), _t('三月'), _t('四月'), _t('五月'), _t('六月'), _t('七月'), _t('八月'), _t('九月'), _t('十月'), _t('冬月'), _t('臘月'))
MONTH_NAMES_PLAIN = (_t('一月'), _t('二月'), _t('三月'), _t('四月'), _t('五月'), _t('六月'), _t('七月'), _t('八月'), _t('九月'), _t('十月'), _t('十一月'), _t('十二月'))
_DIGITS = _t('一二三四五六七八九十')
STEMS = _t('甲乙丙丁戊己庚辛壬癸')
BRANCHES = _t('子丑寅卯辰巳午未申酉戌亥')
ZODIAC = _t('鼠牛虎兔龍蛇馬羊猴雞狗豬')


def _parse(s):
    """解開表格裡的一串文字 → (正月初一, 閏幾月, [((月, 是否閏月), 天數), …])。"""
    start = datetime.date(int(s[:4]), int(s[4:6]), int(s[6:8]))
    c = s[8]
    leap = int(c) if c.isdigit() else 10 + 'ABC'.index(c)
    lengths = [30 if b == '1' else 29 for b in s[9:]]
    seq = []
    for m in range(1, 13):
        seq.append((m, False))
        if m == leap:
            seq.append((m, True))
    if len(seq) != len(lengths):
        raise ValueError(_t('農曆表格式錯誤：') + s)
    return start, leap, list(zip(seq, lengths))


_YEARS = []
for _i, _s in enumerate(_TABLE):
    _st, _lp, _ms = _parse(_s)
    _YEARS.append((FIRST_YEAR + _i, _st, _lp, _ms))
    if _st.year != FIRST_YEAR + _i:          # 正月初一一定落在同一個國曆年的 1～2 月
        raise ValueError(_t('農曆表年份錯誤：') + _s)
del _i, _s, _st, _lp, _ms

RANGE_START = _YEARS[0][1]
RANGE_END = _YEARS[-1][1] + datetime.timedelta(days=sum(n for _, n in _YEARS[-1][3]) - 1)


def in_range(date):
    """這一天在不在支援範圍內（1979 年正月初一 ～ 2056 年臘月最後一天）。"""
    return RANGE_START <= date <= RANGE_END


def to_lunar(date):
    """國曆日期 → (農曆年, 月, 日, 是否閏月)。超出支援範圍回傳 None。"""
    if isinstance(date, datetime.datetime):
        date = date.date()
    if not in_range(date):
        return None
    lo, hi = 0, len(_YEARS) - 1
    while lo < hi:                       # 找出「正月初一 ≤ date」的最後一年
        mid = (lo + hi + 1) // 2
        if _YEARS[mid][1] <= date:
            lo = mid
        else:
            hi = mid - 1
    year, start, leap, months = _YEARS[lo]
    off = (date - start).days
    for (m, is_leap), n in months:
        if off < n:
            return year, m, off + 1, is_leap
        off -= n
    return None                          # 理論上不會到這裡（下一年的正月初一已經接上）


def month_length(year, month, leap=False):
    """農曆某月有幾天（29 或 30）；不在範圍回傳 None。"""
    for y, _, _, months in _YEARS:
        if y == year:
            for (m, lp), n in months:
                if m == month and lp == leap:
                    return n
    return None


def leap_month(year):
    """這個農曆年閏幾月，0＝沒有閏月；不在範圍回傳 None。"""
    for y, _, lp, _ in _YEARS:
        if y == year:
            return lp
    return None


def new_year(year):
    """這個農曆年的正月初一（國曆）。"""
    for y, st, _, _ in _YEARS:
        if y == year:
            return st
    return None


def day_name(day):
    """1 → 初一、10 → 初十、11 → 十一、20 → 二十、21 → 廿一、30 → 三十"""
    if not 1 <= day <= 30:
        raise ValueError(day)
    if day <= 10:
        return _t('初') + _DIGITS[day - 1]
    if day < 20:
        return _t('十') + _DIGITS[day - 11]
    if day == 20:
        return _t('二十')
    if day < 30:
        return _t('廿') + _DIGITS[day - 21]
    return _t('三十')


def month_name(month, leap=False, plain=False):
    """月份名稱：plain=False 用正月、冬月、臘月；plain=True 用一月、十一月、十二月。"""
    names = MONTH_NAMES_PLAIN if plain else MONTH_NAMES
    return (_t('閏') if leap else '') + names[month - 1]


def ganzhi(year):
    """農曆年的天干地支，例如 2026 → 丙午。"""
    return STEMS[(year - 4) % 10] + BRANCHES[(year - 4) % 12]


def zodiac(year):
    """農曆年的生肖，例如 2026 → 馬。"""
    return ZODIAC[(year - 4) % 12]


# 傳統節日（依農曆日期，每年固定；閏月不算）。國定假日每年會調整，這裡不放。
# 想加節日：在這裡加 (月, 日): '名稱'。依節氣的節日（例如清明、冬至）要另外算，這個表做不到。
FESTIVALS = {(1, 1): _t('春節'), (1, 15): _t('元宵'), (5, 5): _t('端午'), (7, 7): _t('七夕'), (7, 15): _t('中元'),
             (8, 15): _t('中秋'), (9, 9): _t('重陽')}


def festival(date):
    """農曆傳統節日名稱（春節、元宵、端午、七夕、中元、中秋、重陽、除夕），不是節日回傳 None。"""
    if isinstance(date, datetime.datetime):
        date = date.date()
    r = to_lunar(date)
    if r is None:
        return None
    _, m, d, lp = r
    if not lp and (m, d) in FESTIVALS:
        return FESTIVALS[(m, d)]
    nxt = date + datetime.timedelta(days=1)
    if date == RANGE_END or to_lunar(nxt)[1:] == (1, 1, False):
        return _t('除夕')                      # 農曆年的最後一天
    return None


def cell_text(date):
    """月曆格子裡的小字。優先順序：節日（例如「中秋」）→ 初一顯示月份（例如「閏六月」）→ 日子（例如「十五」）。
    回傳 (文字, 是否要用強調色)；超出範圍回傳 None。"""
    r = to_lunar(date)
    if r is None:
        return None
    _, m, d, lp = r
    f = festival(date)
    if f:
        return f, True
    if d == 1:
        return month_name(m, lp), True
    return day_name(d), False


def describe(date):
    """完整的農曆說法，例如「丙午年（馬）九月十七」；超出範圍回傳 None。"""
    r = to_lunar(date)
    if r is None:
        return None
    y, m, d, lp = r
    return _t('%s年（%s）%s%s') % (ganzhi(y), zodiac(y), month_name(m, lp), day_name(d))
