"""螢幕用的圖片處理：裁成螢幕大小、調暗、GIF 調速，以及畫月曆卡片。

需要 Pillow 套件（執行「安裝USB套件（選用）.bat」會一起裝）。沒有 Pillow 時，
螢幕頁仍然可以把原始檔案直接傳過去（和官方工具一樣），只是不會自動裁切和調暗。

螢幕韌體用的是 LVGL 圖形庫內建的解碼器：
  - JPG 要用「基本型」（baseline），不要用漸進式（progressive）
  - GIF 用一般的 GIF89a，加上循環播放標記
本程式輸出的檔案都符合這些條件。

主要的函式：
  convert()          任何圖片 → 螢幕用的 JPG 或 GIF（裁切、調暗、調速）
  render_calendar()  畫月曆卡片（Pillow 的 Image），calendar_bytes() 再存成 JPG
想改月曆的樣子（顏色、字的大小、排版）：改 render_calendar()，數字都乘上 k（螢幕寬度／320），
這樣 1.7 吋的小螢幕也會等比例縮小。字型在 FONT_CANDIDATES，Windows 用微軟正黑體。
"""
import calendar
import datetime
import io
import os
import sys
from .i18n import _t

try:
    from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageSequence
    HAVE_PIL = True
    # 新舊版 Pillow 的常數名稱不同
    _R = getattr(Image, 'Resampling', Image)
    LANCZOS = _R.LANCZOS
    _Q = getattr(Image, 'Quantize', Image)
    MEDIANCUT = _Q.MEDIANCUT
    _D = getattr(Image, 'Dither', Image)
    NO_DITHER = _D.NONE
except Exception:  # noqa
    HAVE_PIL = False

MAX_BYTES = 12 * 1024 * 1024     # 留一點餘裕（螢幕上限約 14 MB）


def available():
    """有沒有 Pillow 套件（沒有時螢幕頁只能傳原檔）。"""
    return HAVE_PIL


# ------------------------------------------------------------------ 圖片轉換
def _fit(img, size, mode, bg):
    """mode='cover' 填滿裁切；'contain' 完整放入、空白補黑。"""
    w, h = size
    iw, ih = img.size
    if iw == 0 or ih == 0:
        return Image.new('RGB', size, bg)
    if mode == 'contain':
        s = min(w / float(iw), h / float(ih))
    else:
        s = max(w / float(iw), h / float(ih))
    nw, nh = max(1, int(round(iw * s))), max(1, int(round(ih * s)))
    im = img.resize((nw, nh), LANCZOS)
    out = Image.new('RGB', size, bg)
    out.paste(im, ((w - nw) // 2, (h - nh) // 2))
    return out


def _flatten(frame, bg):
    """透明的地方填上背景色（JPG 和這個螢幕都不支援透明）。"""
    rgba = frame.convert('RGBA')
    base = Image.new('RGBA', rgba.size, bg + (255,))
    base.alpha_composite(rgba)
    return base.convert('RGB')


def _dim(img, brightness):
    """把整張圖調暗（brightness 0.05～1）。螢幕發的光和畫面亮度成正比，調暗就比較不刺眼。"""
    if brightness >= 0.999:
        return img
    return ImageEnhance.Brightness(img).enhance(max(0.05, brightness))


def open_source(path):
    """打開圖片，回傳 (Image, 格數)。"""
    img = Image.open(path)
    frames = getattr(img, 'n_frames', 1)
    return img, frames


def convert(path, size=(320, 240), fit='cover', brightness=1.0, speed=1.0, max_frames=200, bg=(0, 0, 0)):
    """把任何圖片轉成螢幕用的檔案。回傳 (檔案內容 bytes, 說明 dict)。

    靜態圖 → JPG（基本型）；動畫（GIF、動態 WebP／PNG）→ GIF（循環播放）。
    """
    if not HAVE_PIL:
        raise RuntimeError(_t('需要 Pillow 套件才能轉換圖片'))
    with open(path, 'rb') as f:
        raw = f.read()
    with Image.open(io.BytesIO(raw)) as img:        # 用記憶體裡的副本，原檔不會被鎖住
        return _convert(img, raw, size, fit, brightness, speed, max_frames, bg)


def _convert(img, raw, size, fit, brightness, speed, max_frames, bg):
    """convert() 的實際內容（拆開是為了測試時可以直接餵 Image）。"""
    n = getattr(img, 'n_frames', 1)
    # 已經是螢幕大小、而且不用調暗或調速的 JPG／GIF：直接用原檔（不會越轉越大）
    if brightness >= 0.999 and abs(speed - 1.0) < 1e-6 and tuple(img.size) == tuple(size):
        if n <= 1 and img.format == 'JPEG' and not (img.info.get('progressive') or img.info.get('progression')):
            return raw, {'kind': 'jpg', 'frames': 1, 'bytes': len(raw), 'preview': _flatten(img, bg), 'size': size,
                         'original': True}
        if n > 1 and img.format == 'GIF' and n <= max_frames and len(raw) <= MAX_BYTES:
            img.seek(0)
            return raw, {'kind': 'gif', 'frames': n, 'source_frames': n, 'bytes': len(raw),
                         'preview': _flatten(img, bg), 'size': size, 'original': True}
    if n <= 1:
        frame = _dim(_fit(_flatten(img, bg), size, fit, bg), brightness)
        buf = io.BytesIO()
        frame.save(buf, 'JPEG', quality=90, subsampling=2, progressive=False, optimize=True)
        data = buf.getvalue()
        return data, {'kind': 'jpg', 'frames': 1, 'bytes': len(data), 'preview': frame, 'size': size}
    # 動畫
    frames, durations = [], []
    for fr in ImageSequence.Iterator(img):
        d = fr.info.get('duration', img.info.get('duration', 100)) or 100
        frames.append(_dim(_fit(_flatten(fr, bg), size, fit, bg), brightness))
        durations.append(d)
    # 格數太多或檔案太大時，每 step 格取 1 格（播放時間會合併，速度不變）
    step = 1
    while len(frames) / step > max_frames:
        step += 1
    data, used = _encode_gif(frames, durations, step, speed)
    while len(data) > MAX_BYTES and step < len(frames):
        step += 1
        data, used = _encode_gif(frames, durations, step, speed)
    info = {'kind': 'gif', 'frames': used, 'source_frames': len(frames), 'bytes': len(data),
            'preview': frames[0], 'size': size, 'skipped': step - 1}
    return data, info


def _encode_gif(frames, durations, step, speed):
    """所有格子共用一組 255 色調色盤（顏色不會一格一格閃），不加雜訊抖動，檔案比較小。"""
    idx = list(range(0, len(frames), step))
    sample = [frames[i] for i in idx[::max(1, len(idx) // 8)]][:8]
    w, h = frames[0].size
    mont = Image.new('RGB', (w, h * len(sample)))
    for i, f in enumerate(sample):
        mont.paste(f, (0, h * i))
    pal = mont.quantize(colors=255, method=MEDIANCUT)
    picked, durs = [], []
    for i in idx:
        picked.append(frames[i].quantize(palette=pal, dither=NO_DITHER))
        d = sum(durations[i:i + step]) / max(speed, 0.05)
        durs.append(int(max(20, min(d, 10000))))
    buf = io.BytesIO()
    picked[0].save(buf, 'GIF', save_all=True, append_images=picked[1:], duration=durs, loop=0, disposal=1,
                   optimize=True)
    return buf.getvalue(), len(picked)


def describe(info):
    """轉換結果的一行說明（顯示在螢幕頁），傳送時間用實測約每秒 21 KB 估算（127,700 位元組約 6 秒）。"""
    kb = info['bytes'] / 1024.0
    if info['kind'] == 'jpg':
        t = _t('靜態圖（JPG），%d×%d，%.0f KB') % (info['size'][0], info['size'][1], kb)
    else:
        t = _t('動畫（GIF），%d×%d，%d 格，%.0f KB') % (info['size'][0], info['size'][1], info['frames'], kb)
        if info.get('skipped'):
            t += _t('（原本 %d 格，為了檔案大小每 %d 格取 1 格）') % (info['source_frames'], info['skipped'] + 1)
    if info.get('original'):
        t += _t('；尺寸剛好，直接用原檔')
    sec = info['bytes'] / 21000.0
    t += _t('；傳送約 %d 秒') % max(1, int(round(sec)))
    return t


def check_raw(data):
    """不轉換、直接傳原檔時的檢查（官方工具不檢查，這裡先提醒）。回傳 [提醒]。"""
    notes = []
    if data[:3] == b'GIF':
        pass
    elif data[:2] == b'\xff\xd8':
        if b'\xff\xc2' in data[:65536]:
            notes.append(_t('這是「漸進式」JPG，螢幕可能顯示不出來，建議用「轉換」'))
    else:
        notes.append(_t('不是 JPG 或 GIF，螢幕大概無法顯示，建議用「轉換」'))
    if len(data) >= 0xE00000:
        notes.append(_t('檔案超過螢幕上限（約 14 MB）'))
    return notes


# ------------------------------------------------------------------ 月曆卡片
FONT_CANDIDATES = [
    # Windows（繁體中文）
    r'C:\Windows\Fonts\msjhbd.ttc', r'C:\Windows\Fonts\msjh.ttc', r'C:\Windows\Fonts\msjhl.ttc',
    r'C:\Windows\Fonts\mingliu.ttc', r'C:\Windows\Fonts\msyh.ttc',
    # macOS
    '/System/Library/Fonts/PingFang.ttc', '/System/Library/Fonts/STHeiti Medium.ttc',
    # Linux
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc',
]


def _font_path():
    """找一個電腦裡有的中文字型檔，都找不到時回傳 None（會用 Pillow 內建字型，中文會變方塊）。"""
    windir = os.environ.get('WINDIR')
    cands = list(FONT_CANDIDATES)
    if windir:
        cands = [os.path.join(windir, 'Fonts', n) for n in ('msjhbd.ttc', 'msjh.ttc', 'msjhl.ttc', 'msyh.ttc')] + cands
    for p in cands:
        if os.path.exists(p):
            return p
    return None


_FONT_CACHE = {}


def _font(px, bold=False):
    """取得某個大小的字型（有快取）。"""
    key = (px, bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    p = _font_path()
    f = None
    if p:
        try:
            # ttc 第 0 個通常是繁體中文；Noto CJK 的 ttc 選 TC（索引 2～3 之間），找不到就用 0
            idx = 0
            if 'NotoSansCJK' in p:
                idx = 2
            f = ImageFont.truetype(p, px, index=idx)
        except Exception:  # noqa
            try:
                f = ImageFont.truetype(p, px)
            except Exception:  # noqa
                f = None
    if f is None:
        try:
            f = ImageFont.load_default(size=px)
        except TypeError:
            f = ImageFont.load_default()
    _FONT_CACHE[key] = f
    return f


def _mix(c, k):
    """顏色乘上 k（k<1 變暗），例如週末用比較暗的強調色。"""
    return tuple(int(round(v * k)) for v in c)


def _hex(c):
    """'#e8b443' → (232, 180, 67)。"""
    c = c.lstrip('#')
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


WEEK_SHORT = _t('一,二,三,四,五,六,日').split(',')
MONTH_TITLES = _t('1月,2月,3月,4月,5月,6月,7月,8月,9月,10月,11月,12月').split(',')


def _rrect(d, box, r, fill):
    """圓角矩形（標出今天用）。"""
    try:
        d.rounded_rectangle(box, radius=r, fill=fill)
    except AttributeError:            # 很舊的 Pillow 沒有圓角矩形
        d.rectangle(box, fill=fill)


def lunar_fits(size):
    """這個螢幕大小放不放得下農曆小字（160×128 的小螢幕字太小，看不清楚就不放）。"""
    return size[0] >= 240


def render_calendar(year, month, size=(320, 240), today=None, monday_first=False, accent='#e8b443',
                    brightness=0.8, lunar=False):
    """深色月曆卡片（像手環的日曆畫面）。
    today=datetime.date 會把那天標出來；lunar=True 每個日期下面加農曆小字（只支援 1979～2056 年）。"""
    if not HAVE_PIL:
        raise RuntimeError(_t('需要 Pillow 套件才能產生月曆'))
    from . import lunar as LU
    W, H = size
    k = W / 320.0
    use_lunar = (bool(lunar) and lunar_fits(size) and
                 (LU.in_range(datetime.date(year, month, 1)) or
                  LU.in_range(datetime.date(year, month, calendar.monthrange(year, month)[1]))))
    img = Image.new('RGB', size, (0, 0, 0))
    d = ImageDraw.Draw(img)
    acc = _hex(accent)
    text = (225, 225, 225)
    muted = (110, 110, 115)
    lunar_col = (125, 125, 130)
    weekend = _mix(acc, 0.75)
    is_today = today is not None and today.year == year and today.month == month

    if use_lunar:
        f_big = _font(int(26 * k), True)
        f_small = _font(int(14 * k))
        f_tiny = _font(max(10, int(12 * k)))
        f_day = _font(int(15 * k), True)
        f_lu = _font(max(10, int(11 * k)))
        f_wk = _font(int(12 * k))
        top = int(40 * k)
        gap = int(20 * k)
    else:
        f_big = _font(int(30 * k), True)
        f_small = _font(int(15 * k))
        f_day = _font(int(17 * k), True)
        f_wk = _font(int(13 * k))
        top = int(50 * k)
        gap = int(26 * k)

    # 標題：大字月份＋小字年份；右邊是今天（和農曆）
    title = MONTH_TITLES[month - 1]
    tx = int(14 * k)
    d.text((tx, int((4 if use_lunar else 6) * k)), title, font=f_big, fill=acc)
    tw = d.textlength(title, font=f_big)
    yy = int((15 if use_lunar else 19) * k)
    d.text((int(tx + tw + 8 * k), yy), '%d' % year, font=f_small, fill=muted)
    right = W - int(14 * k)
    if use_lunar:
        line2 = None
        if is_today:
            t1 = _t('%d日 星期%s') % (today.day, WEEK_SHORT[today.weekday()])
            d.text((right - d.textlength(t1, font=f_small), int(3 * k)), t1, font=f_small, fill=text)
            r = LU.to_lunar(today)
            if r:
                line2 = _t('%s年 %s%s') % (LU.ganzhi(r[0]), LU.month_name(r[1], r[3]), LU.day_name(r[2]))
        else:
            last = datetime.date(year, month, calendar.monthrange(year, month)[1])
            r = LU.to_lunar(last)
            if r:
                line2 = _t('%s年（%s）') % (LU.ganzhi(r[0]), LU.zodiac(r[0]))
        if line2:
            y2 = int(21 * k) if is_today else yy
            d.text((right - d.textlength(line2, font=f_tiny), y2), line2, font=f_tiny,
                   fill=muted if is_today else lunar_col)
    elif is_today:
        t2 = _t('%d日 星期%s') % (today.day, WEEK_SHORT[today.weekday()])
        d.text((right - d.textlength(t2, font=f_small), yy), t2, font=f_small, fill=text)

    # 星期列
    order = list(range(7)) if monday_first else [6, 0, 1, 2, 3, 4, 5]
    cw = (W - int(16 * k)) / 7.0
    x0 = int(8 * k)
    for i, wdx in enumerate(order):
        ch = WEEK_SHORT[wdx]
        cx = x0 + cw * i + cw / 2
        col = weekend if wdx >= 5 else muted
        d.text((cx - d.textlength(ch, font=f_wk) / 2, top), ch, font=f_wk, fill=col)
    line_y = top + gap - int(6 * k)
    d.line((x0, line_y, W - x0, line_y), fill=(40, 40, 44), width=max(1, int(k)))

    # 日期格
    cal = calendar.Calendar(firstweekday=0 if monday_first else 6)
    weeks = cal.monthdayscalendar(year, month)
    gy = top + gap
    ch_ = (H - gy - int((3 if use_lunar else 6) * k)) / float(max(len(weeks), 5))
    for r_, week in enumerate(weeks):
        for c, day in enumerate(week):
            if not day:
                continue
            cx = x0 + cw * c + cw / 2
            cy = gy + ch_ * r_ + ch_ / 2
            s = '%d' % day
            wdx = order[c]
            col = weekend if wdx >= 5 else text
            mark = is_today and today.day == day
            date = datetime.date(year, month, day)
            lu = LU.cell_text(date) if use_lunar else None
            if mark:
                if lu:
                    _rrect(d, (cx - cw * 0.46, cy - ch_ * 0.47, cx + cw * 0.46, cy + ch_ * 0.47), int(6 * k), acc)
                else:
                    rad = min(cw, ch_) * 0.46
                    d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=acc)
                col = (20, 20, 20)
            tw = d.textlength(s, font=f_day)
            bbox = d.textbbox((0, 0), s, font=f_day)
            th = bbox[3] - bbox[1]
            if lu:
                lt, strong = lu
                lb = d.textbbox((0, 0), lt, font=f_lu)
                lh = lb[3] - lb[1]
                inner = int((3 if len(weeks) <= 5 else 1) * k)      # 六排的月份比較擠，兩行字靠近一點
                total = th + inner + lh
                ty = cy - total / 2
                d.text((cx - tw / 2, ty - bbox[1]), s, font=f_day, fill=col)
                lcol = (45, 45, 45) if mark else (acc if strong else lunar_col)
                d.text((cx - d.textlength(lt, font=f_lu) / 2, ty + th + inner - lb[1]), lt, font=f_lu,
                       fill=lcol)
            else:
                d.text((cx - tw / 2, cy - th / 2 - bbox[1]), s, font=f_day, fill=col)
    return _dim(img, brightness)


def calendar_bytes(year, month, size=(320, 240), **kw):
    """畫月曆並存成 JPG，回傳 (檔案內容, 說明 dict)。參數同 render_calendar。"""
    img = render_calendar(year, month, size, **kw)
    buf = io.BytesIO()
    img.save(buf, 'JPEG', quality=92, subsampling=0, progressive=False, optimize=True)
    data = buf.getvalue()
    return data, {'kind': 'jpg', 'frames': 1, 'bytes': len(data), 'preview': img, 'size': size}


def month_shift(year, month, delta):
    """往後（或往前）幾個月，例如 (2026, 12, 1) → (2027, 1)。"""
    m = month - 1 + delta
    return year + m // 12, m % 12 + 1


def today():
    """今天的日期（拆出來是為了測試時可以替換）。"""
    return datetime.date.today()
