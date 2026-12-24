"""畫鍵盤：每顆鍵顯示「實體鍵名」和「目前功能」，可以點選。

按鍵頁、旋鈕頁、燈光頁都用這個元件。每顆鍵要顯示什麼由呼叫的頁面決定：
  info_fn(key) 回傳 dict，可以有：
    'main'     鍵上的大字（目前功能），'' 代表只顯示鍵名
    'label'    鍵上的小字（實體鍵名），預設是 key.label
    'fill'     底色    'outline' 框線顏色    'text' 字的顏色    'main_color' 大字顏色
    'changed'  True 時加金框（和官方預設不同）    'badge' 右上角小字    'tooltip' 滑鼠停留時的說明
  on_click(key, event) 點了某顆鍵；點到螢幕那一塊時 key 是 SCREEN_BLOCK
  hw_fn() 告訴它旋鈕裝在哪、螢幕有沒有裝（決定畫圓圈、畫螢幕）
按鍵座標來自 keymap.json（models.Key 的 x、y、w、h），_transform() 把它縮放到元件大小。
"""
import tkinter as tk
import tkinter.font as tkfont

from .. import models
from . import theme as T
from ..i18n import _t

SCREEN_BLOCK = 'screen'     # 鍵盤圖上「螢幕」那一塊被點時，on_click 收到的值


def _rounded(cv, x1, y1, x2, y2, r, **kw):
    """在 Canvas 上畫圓角矩形（tkinter 沒有內建，用平滑多邊形做）。"""
    r = max(1, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2,
           x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


class KeyboardCanvas(tk.Canvas):
    """可以點的鍵盤圖（參數見檔案開頭）。led 不是 None 時進入燈光預覽模式：每顆鍵塗上燈的顏色。"""

    def __init__(self, master, model, width=940, on_click=None, info_fn=None, hw_fn=None, **kw):
        tk.Canvas.__init__(self, master, bg=T.PANEL, highlightthickness=0, bd=0, **kw)
        self.model = model
        self.on_click = on_click
        self.info_fn = info_fn or (lambda key: {})
        # hw_fn() -> {'knobs': 已裝旋鈕的位置集合（None = 還沒設定）, 'screen': 螢幕有沒有裝}
        self.hw_fn = hw_fn or (lambda: {'knobs': None, 'screen': False})
        self.selected = set()
        self.led = None
        self._items = {}
        self._poly = {}
        self._tip = T.Tooltip(self, lambda: None)
        self._hover = None
        self.bind('<Configure>', lambda e: self.redraw())
        self.bind('<Motion>', self._motion)
        self.bind('<Leave>', lambda e: (self._tip.hide(), setattr(self, '_hover', None)))
        self.configure(width=width, height=int(width * 0.43))

    # ------------------------------------------------------------ 幾何
    def key_rect(self, key):
        """按鍵的範圍（keymap 座標）。旋鈕位置的四格合併成一個方塊。"""
        kn = key.knob_of
        if kn is not None:
            parts = [k for _, k in kn.parts()]
            x1 = min(k.x for k in parts)
            y1 = min(k.y for k in parts)
            x2 = max(k.x + k.w for k in parts)
            y2 = max(k.y + k.h for k in parts)
            return x1, y1, x2, y2
        return key.x, key.y, key.x + key.w, key.y + key.h

    def _transform(self):
        """keymap 座標 → 畫面座標的縮放比例和位移 (s, ox, oy)，鍵盤會置中並保持比例。"""
        bx1, by1, bx2, by2 = self.model.bbox
        w = max(self.winfo_width(), 200)
        h = max(self.winfo_height(), 100)
        m = 18
        sx = (w - 2 * m) / float(bx2 - bx1 + 8)
        sy = (h - 2 * m) / float(by2 - by1 + 8)
        s = min(sx, sy)
        ox = (w - (bx2 - bx1) * s) / 2.0 - bx1 * s
        oy = (h - (by2 - by1) * s) / 2.0 - by1 * s
        return s, ox, oy

    # ------------------------------------------------------------ 繪圖
    def redraw(self):
        """全部重畫（大小改變、選取改變、設定改變時）。"""
        self.delete('all')
        self._items = {}
        self._poly = {}
        if self.model is None:
            return
        s, ox, oy = self._transform()
        bx1, by1, bx2, by2 = self.model.bbox
        _rounded(self, bx1 * s + ox - 12, by1 * s + oy - 14, bx2 * s + ox + 12, by2 * s + oy + 12, 14,
                 fill='#11141c', outline='#2b3040')
        self.create_line(bx1 * s + ox, by1 * s + oy - 10, bx2 * s + ox, by1 * s + oy - 10, fill=T.ACCENT, width=3)
        hw = self.hw_fn() or {}
        screen = bool(hw.get('screen'))
        for key in self.model.visible_keys():
            if screen and key.name in models.SCREEN_KEYS:
                continue
            self._draw_key(key, s, ox, oy)
        if screen:
            self._draw_screen(s, ox, oy)

    def knob_installed(self, key):
        """這個位置現在裝的是旋鈕嗎？（沒設定過時一律當作「可以裝」並畫圓圈）"""
        if key.knob_of is None:
            return False
        knobs = (self.hw_fn() or {}).get('knobs')
        return knobs is None or key.knob_of.base in knobs

    def _draw_screen(self, s, ox, oy):
        """裝著螢幕時，把 Ins～PgDn 那 6 顆鍵的範圍畫成一塊「螢幕」。"""
        ks = [k for k in self.model.keys if k.name in models.SCREEN_KEYS]
        if not ks:
            return
        x1 = min(k.x for k in ks)
        y1 = min(k.y for k in ks)
        x2 = max(k.x + k.w for k in ks)
        y2 = max(k.y + k.h for k in ks)
        g = 1.6
        X1, Y1, X2, Y2 = x1 * s + ox + g, y1 * s + oy + g, x2 * s + ox - g, y2 * s + oy - g
        sel = SCREEN_BLOCK in self.selected
        _rounded(self, X1, Y1, X2, Y2, 6 * s / 1.3, fill='#05070b', outline='#ffffff' if sel else T.ACCENT_DARK,
                 width=2.5 if sel else 1.5, tags=('screen',))
        f1 = self._font(max(10, int(10 * s)), True)
        f2 = self._font(max(8, int(7.5 * s)))
        self.create_text((X1 + X2) / 2, (Y1 + Y2) / 2 - 6 * s / 1.3, text=_t('螢幕'), fill=T.ACCENT, font=f1,
                         tags=('screen',))
        self.create_text((X1 + X2) / 2, (Y1 + Y2) / 2 + 9 * s / 1.3, text=_t('點一下看選項'), fill=T.MUTED, font=f2,
                         tags=('screen',))
        self.tag_bind('screen', '<Button-1>', lambda e: self._click(SCREEN_BLOCK, e))
        self._items['screen'] = SCREEN_BLOCK

    def _draw_key(self, key, s, ox, oy):
        """畫一顆鍵：圓角方塊＋（旋鈕的話）圓圈＋鍵名＋目前功能。"""
        x1, y1, x2, y2 = self.key_rect(key)
        g = 1.6
        X1, Y1, X2, Y2 = x1 * s + ox + g, y1 * s + oy + g, x2 * s + ox - g, y2 * s + oy - g
        info = self.info_fn(key) or {}
        fill = info.get('fill') or T.KEY_FACE
        if self.led is not None:
            loc_rgb = None if self.knob_installed(key) else self.led.get(key.loc)   # 旋鈕沒有燈
            if loc_rgb is not None:
                fill = T.hex_rgb(loc_rgb) if hasattr(T, 'hex_rgb') else '#%02x%02x%02x' % tuple(
                    max(0, min(255, int(c))) for c in loc_rgb)
            else:
                fill = '#0d0f14'
        outline = info.get('outline') or T.KEY_EDGE
        width = 1
        if key in self.selected or (key.knob_of is not None and any(k in self.selected
                                                                    for _, k in key.knob_of.parts())):
            outline, width = '#ffffff', 2.5
        elif info.get('changed'):
            outline, width = T.ACCENT, 2
        tag = 'k%d' % key.logic
        poly = _rounded(self, X1, Y1, X2, Y2, 5 * s / 1.3, fill=fill, outline=outline, width=width, tags=(tag, 'key'))
        self._poly[key] = poly
        if self.knob_installed(key):
            cx, cy = (X1 + X2) / 2, (Y1 + Y2) / 2
            r = min(X2 - X1, Y2 - Y1) / 2 - 2
            self.create_oval(cx - r, cy - r, cx + r, cy + r, outline='#c9a24a', width=1.5, tags=(tag,))
        lbl = info.get('label', key.label)
        main = info.get('main', '')
        light = self.led is not None and fill not in (T.KEY_FACE, '#0d0f14')
        txt = '#111111' if light and self._is_bright(fill) else (info.get('text') or T.KEY_TEXT)
        # 字的大小跟著鍵的大小走（用像素指定，螢幕縮放 150% 時也不會擠出鍵外）
        small_px = max(8, int(8.2 * s))
        main_px = max(9, int(9.6 * s))
        w = X2 - X1 - 4
        h = Y2 - Y1
        if main and main != lbl:
            t1, f1 = self._layout(lbl, w, h, small_px, False, 7, one_line=True)
            sh = f1.metrics('linespace')
            self.create_text(X1 + 3, Y1 + 1, text=t1, anchor='nw', fill=T.MUTED if not light else txt, font=f1,
                             tags=(tag,))
            t2, f2 = self._layout(main, w, h - sh - 2, main_px, True, 8)
            self.create_text((X1 + X2) / 2, Y1 + sh + (h - sh) / 2.0, text=t2,
                             fill=info.get('main_color') or txt, font=f2, tags=(tag,), justify='center')
        else:
            t2, f2 = self._layout(lbl, w, h - 4, main_px, False, 8)
            self.create_text((X1 + X2) / 2, (Y1 + Y2) / 2, text=t2, fill=txt, font=f2, tags=(tag,),
                             justify='center')
        if info.get('badge'):
            self.create_text(X2 - 2, Y1 + 2, text=info['badge'], anchor='ne', fill=T.ACCENT,
                             font=self._font(small_px, True), tags=(tag,))
        self.tag_bind(tag, '<Button-1>', lambda e, k=key: self._click(k, e))
        self._items[tag] = key

    @staticmethod
    def _is_bright(hexcol):
        """顏色夠亮嗎（亮的底色上要用黑字）。"""
        try:
            r, g, b = int(hexcol[1:3], 16), int(hexcol[3:5], 16), int(hexcol[5:7], 16)
        except (ValueError, IndexError):
            return False
        return (0.299 * r + 0.587 * g + 0.114 * b) > 150

    _fonts = {}

    def _font(self, size_px, bold=False):
        """以像素指定大小的字型（size 給負數＝像素），有快取。"""
        k = (size_px, bold)
        f = KeyboardCanvas._fonts.get(k)
        if f is None:
            f = tkfont.Font(self, family=T.FONT_FAMILY, size=-size_px, weight='bold' if bold else 'normal')
            KeyboardCanvas._fonts[k] = f
        return f

    def _layout(self, text, width, height, base, bold, min_px, one_line=False):
        """決定文字要用多大的字、要不要分兩行。回傳 (文字, 字型)。"""
        text = str(text or '')
        if not text:
            return '', self._font(base, bold)
        if '\n' not in text:
            for size in range(base, min_px - 1, -1):
                f = self._font(size, bold)
                if f.measure(text) <= width:
                    return text, f
        if not one_line:
            for size in range(base, min_px - 1, -1):
                f = self._font(size, bold)
                if 2 * f.metrics('linespace') <= height + 3:
                    return self._fit(text, width, f, 2), f
        f = self._font(min_px, bold)
        return self._fit(text, width, f, 1), f

    @staticmethod
    def _fit(text, width_px, font, max_lines=2):
        """把文字切成最多 max_lines 行，每行不超過 width_px，放不下的用「…」。"""
        if not text:
            return ''
        width_px = max(8, width_px)
        lines = []
        for para in str(text).split('\n'):
            cur = ''
            for ch in para:
                if font.measure(cur + ch) <= width_px or not cur:
                    cur += ch
                    continue
                # 英文單字盡量不要切斷
                cut = cur.rfind(' ')
                if ch != ' ' and cut > 0 and ord(ch) < 0x2E80:
                    lines.append(cur[:cut])
                    cur = cur[cut + 1:] + ch
                else:
                    lines.append(cur)
                    cur = '' if ch == ' ' else ch
            lines.append(cur)
        if len(lines) > max_lines:
            keep = lines[:max_lines]
            last = keep[-1]
            while last and font.measure(last + '…') > width_px:
                last = last[:-1]
            keep[-1] = last + '…'
            lines = keep
        return '\n'.join(l.strip() for l in lines)

    def _click(self, key, event):
        if self.on_click:
            self.on_click(key, event)

    def _motion(self, e):
        """滑鼠移動：換到另一顆鍵時顯示那顆鍵的說明。"""
        items = self.find_overlapping(e.x, e.y, e.x, e.y)
        key = None
        for it in items:
            for tg in self.gettags(it):
                if tg in self._items:
                    key = self._items[tg]
        if key is not self._hover:
            self._hover = key
            self._tip.hide()
            if key == SCREEN_BLOCK:
                self._tip.show(_t('螢幕模組裝在這裡（原本是 Ins、Home、PgUp、Del、End、PgDn 六顆鍵）。\n'
                               '點一下：前往「螢幕」頁，或設定拆掉螢幕後這 6 顆鍵的功能。'),
                               self.winfo_rootx() + e.x + 16, self.winfo_rooty() + e.y + 18)
            elif key is not None:
                info = self.info_fn(key) or {}
                tip = info.get('tooltip')
                if tip:
                    self._tip.show(tip, self.winfo_rootx() + e.x + 16, self.winfo_rooty() + e.y + 18)

    def update_led(self, led):
        """只更新顏色（動畫用，比重畫快）。"""
        self.led = led
        if not self._poly:
            self.redraw()
            return
        for key, item in self._poly.items():
            rgb = None if self.knob_installed(key) else led.get(key.loc)
            fill = hex_rgb(rgb) if rgb is not None else '#0d0f14'
            try:
                self.itemconfigure(item, fill=fill)
            except tk.TclError:
                pass

    def key_at(self, x, y):
        """滑鼠位置底下的按鍵（螢幕那一塊不算）。"""
        for it in reversed(self.find_overlapping(x, y, x, y)):
            for tg in self.gettags(it):
                if tg in self._items and self._items[tg] != SCREEN_BLOCK:
                    return self._items[tg]
        return None

    def set_selected(self, keys):
        """設定被選取的鍵（白色粗框）。"""
        self.selected = set(keys)
        self.redraw()

    def set_led(self, led):
        """進入／離開燈光預覽。led = {燈位置 LocationCode: (r, g, b)}，None 代表一般模式。"""
        self.led = led
        self.redraw()


def hex_rgb(rgb):
    """(r, g, b) → '#rrggbb'。"""
    return '#%02x%02x%02x' % tuple(max(0, min(255, int(round(c)))) for c in rgb)


T.hex_rgb = hex_rgb      # 讓其他頁面也能用 T.hex_rgb
