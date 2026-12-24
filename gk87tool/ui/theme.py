"""外觀：顏色、字型、常用小元件。

想換配色：改下面的顏色常數（BG 視窗底色、PANEL 卡片底色、ACCENT 強調色…），整個程式都會跟著變。
ttk 元件的樣式（按鈕、分頁、下拉選單）在 setup_style() 裡設定，用的是 tkinter 內建的 'clam' 主題再改顏色。

高解析度螢幕：Windows 顯示設定 150% 時 SCALE = 1.5。寫介面時，像素數字一律包在 px() 裡
（例如 padx=px(8)），字型用 font()（以點數計算，Tk 會自己縮放），這樣在各種縮放比例下大小才一致。

常用小元件：
  Tooltip        滑鼠停在元件上顯示說明
  ScrollFrame    可以捲動的框（內容放在 .inner）
  segmented()    一排像分頁的按鈕
  WrapLabel／WrapTkLabel／wrap_label()  會自動換行的文字（中文換行規則見下面「中文換行」）
"""
import sys
import tkinter as tk
from tkinter import ttk
import tkinter.font as tkfont

from ..i18n import LANG

BG = '#171a24'          # 視窗底色
PANEL = '#20242f'       # 卡片、面板底色
PANEL2 = '#282d3a'      # 按鈕、輸入框底色
LINE = '#363c4d'        # 框線
TEXT = '#e8e9ee'        # 一般文字
MUTED = '#9aa0b0'       # 次要文字（說明）
DIM = '#6b7184'         # 停用的文字
ACCENT = '#e8b443'      # GK87 Pro 的金色飾條
ACCENT_DARK = '#a67c22'
OK = '#5fbf7f'          # 成功（綠）
WARN = '#e6a23c'        # 注意（橘）
BAD = '#e05d5d'         # 錯誤（紅）
BLUE = '#5b9cf0'
PURPLE = '#a986ef'
CYAN = '#4cc3c9'

# 鍵盤圖上的按鍵顏色
KEY_FACE = '#2c3242'
KEY_EDGE = '#151821'
KEY_TEXT = '#e9ebf2'

# 按鍵功能分類 → 鍵盤圖上的底色（分類代碼見 catalog.CATEGORIES；None＝用一般按鍵的顏色）
CATEGORY_COLORS = {
    'basic': None, 'combo': '#35507a', 'media': '#2f5d73', 'mouse': '#5a4d2a', 'light': '#2f6550',
    'layer': '#2f6550', 'space': '#4a3f73', 'macro': '#5b3f80', 'disable': '#6b2f35', 'other': '#555555',
}

FONT_FAMILY = None
SCALE = 1.0          # 螢幕縮放（Windows 顯示設定 150% → 1.5）


def px(n):
    """把設計時（100% 縮放）的像素數換成目前螢幕的像素數。"""
    return int(round(n * SCALE))


def nb(text):
    """中文和英數之間的空白換成不換行空白，避免 Tk 在那裡提早斷行。"""
    if not text or LANG == 'en':          # 英文本來就靠空白換行
        return text
    out = []
    n = len(text)
    for i, ch in enumerate(text):
        if ch == ' ' and 0 < i < n - 1:
            a, b = text[i - 1], text[i + 1]
            if ord(a) > 0x2E80 or ord(b) > 0x2E80 or a.isalnum() and b.isalnum():
                out.append('\u00a0')
                continue
        out.append(ch)
    return ''.join(out)


def pick_font(root):
    """挑一個電腦裡有的中文字型（Windows 是微軟正黑體）。"""
    global FONT_FAMILY
    fams = set(tkfont.families(root))
    first = {'en': ('Segoe UI', 'Noto Sans', 'DejaVu Sans'),
             'zh-CN': ('Microsoft YaHei UI', 'Microsoft YaHei', 'Noto Sans CJK SC', 'PingFang SC')}.get(LANG, ())
    for f in first + ('Microsoft JhengHei UI', 'Microsoft JhengHei', '微軟正黑體', 'Noto Sans CJK TC', 'Noto Sans TC',
              'PingFang TC', 'Heiti TC', 'Microsoft YaHei UI', 'Noto Sans CJK SC', 'Arial Unicode MS'):
        if f in fams:
            FONT_FAMILY = f
            return f
    FONT_FAMILY = 'TkDefaultFont'
    return FONT_FAMILY


def font(size=10, bold=False):
    """字型設定（size 是點數）。"""
    return (FONT_FAMILY or 'TkDefaultFont', size, 'bold' if bold else 'normal')


def enable_dpi_awareness():
    """告訴 Windows 本程式會自己處理高解析度，畫面才不會被放大成模糊的樣子。要在建立視窗前呼叫。"""
    if sys.platform == 'win32':
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


def setup_style(root):
    """設定整個程式的外觀（字型、縮放比例、所有 ttk 樣式）。程式啟動時呼叫一次。
    樣式名稱例如 'Accent.TButton'（金色按鈕）、'Danger.TButton'（紅色按鈕）、'Muted.TLabel'（灰色說明文字）。"""
    global SCALE
    pick_font(root)
    try:
        SCALE = max(1.0, min(3.0, root.winfo_fpixels('1i') / 96.0))
    except tk.TclError:
        SCALE = 1.0
    root.configure(bg=BG)
    st = ttk.Style(root)
    try:
        st.theme_use('clam')
    except tk.TclError:
        pass
    base = font(10)
    st.configure('.', background=PANEL, foreground=TEXT, fieldbackground=PANEL2, bordercolor=LINE,
                 lightcolor=PANEL2, darkcolor=PANEL, troughcolor=BG, font=base, insertcolor=TEXT)
    st.map('.', background=[('disabled', PANEL), ('active', '#343a4b')], foreground=[('disabled', DIM)],
           selectbackground=[('!focus', '#4a5166')], selectforeground=[('!focus', TEXT)])
    st.configure('.', selectbackground=ACCENT_DARK, selectforeground='#ffffff')
    st.configure('TFrame', background=PANEL)
    st.configure('Bg.TFrame', background=BG)
    st.configure('Card.TFrame', background=PANEL)
    st.configure('Panel2.TFrame', background=PANEL2)
    st.configure('TLabel', background=PANEL, foreground=TEXT)
    st.configure('Bg.TLabel', background=BG, foreground=TEXT)
    st.configure('Muted.TLabel', background=PANEL, foreground=MUTED)
    st.configure('BgMuted.TLabel', background=BG, foreground=MUTED)
    st.configure('Title.TLabel', background=PANEL, foreground=TEXT, font=font(14, True))
    st.configure('BigTitle.TLabel', background=BG, foreground=TEXT, font=font(17, True))
    st.configure('Section.TLabel', background=PANEL, foreground=ACCENT, font=font(11, True))
    st.configure('P2.TLabel', background=PANEL2, foreground=TEXT)
    st.configure('P2Muted.TLabel', background=PANEL2, foreground=MUTED)
    st.configure('TButton', background=PANEL2, foreground=TEXT, bordercolor=LINE, focuscolor=ACCENT,
                 padding=(px(10), px(5)), relief='flat', lightcolor=PANEL2, darkcolor=PANEL2)
    st.map('TButton', background=[('disabled', PANEL), ('pressed', '#2a2f3d'), ('active', '#343a4b')],
           lightcolor=[('pressed', '#2a2f3d'), ('active', '#343a4b')],
           darkcolor=[('pressed', '#2a2f3d'), ('active', '#343a4b')],
           bordercolor=[('alternate', ACCENT_DARK)], foreground=[('disabled', DIM)])
    st.configure('Accent.TButton', background=ACCENT, foreground='#1a1a1a', font=font(10, True), bordercolor=ACCENT,
                 lightcolor=ACCENT, darkcolor=ACCENT)
    st.map('Accent.TButton', background=[('disabled', '#5a5040'), ('pressed', ACCENT_DARK), ('active', '#f3c766')],
           lightcolor=[('disabled', '#5a5040'), ('pressed', ACCENT_DARK), ('active', '#f3c766')],
           darkcolor=[('disabled', '#5a5040'), ('pressed', ACCENT_DARK), ('active', '#f3c766')],
           foreground=[('disabled', '#2a2a2a')])
    st.configure('Danger.TButton', background='#5a2a30', foreground='#ffd9d9', bordercolor='#7a3a40',
                 lightcolor='#5a2a30', darkcolor='#5a2a30')
    st.map('Danger.TButton', background=[('disabled', PANEL), ('pressed', '#4a2228'), ('active', '#73343b')],
           lightcolor=[('pressed', '#4a2228'), ('active', '#73343b')],
           darkcolor=[('pressed', '#4a2228'), ('active', '#73343b')], foreground=[('disabled', DIM)])
    st.configure('Nav.TButton', background=BG, foreground=MUTED, anchor='w', padding=(px(16), px(9)), font=font(11),
                 bordercolor=BG, lightcolor=BG, darkcolor=BG)
    st.map('Nav.TButton', background=[('pressed', PANEL), ('active', PANEL)], foreground=[('active', TEXT)],
           lightcolor=[('active', PANEL)], darkcolor=[('active', PANEL)])
    st.configure('NavOn.TButton', background=PANEL, foreground=ACCENT, anchor='w', padding=(px(16), px(9)),
                 font=font(11, True), bordercolor=PANEL, lightcolor=PANEL, darkcolor=PANEL)
    st.map('NavOn.TButton', background=[('active', PANEL)], lightcolor=[('active', PANEL)],
           darkcolor=[('active', PANEL)])
    st.configure('Seg.TButton', background=PANEL2, foreground=MUTED, padding=(px(12), px(5)))
    st.map('Seg.TButton', background=[('pressed', '#2a2f3d'), ('active', '#343a4b')], foreground=[('active', TEXT)])
    st.configure('SegOn.TButton', background=ACCENT, foreground='#1a1a1a', padding=(px(12), px(5)),
                 font=font(10, True), lightcolor=ACCENT, darkcolor=ACCENT, bordercolor=ACCENT)
    st.map('SegOn.TButton', background=[('pressed', ACCENT_DARK), ('active', '#f3c766')],
           lightcolor=[('active', '#f3c766')], darkcolor=[('active', '#f3c766')])
    ind = dict(indicatorbackground=KEY_EDGE, indicatorforeground=ACCENT, upperbordercolor=MUTED,
               lowerbordercolor=MUTED, focuscolor=PANEL, indicatorsize=px(13),
               indicatormargin=(px(1), px(1), px(5), px(1)))
    for name in ('TCheckbutton', 'TRadiobutton'):
        st.configure(name, background=PANEL, foreground=TEXT, **ind)
        st.map(name, background=[('active', PANEL)], foreground=[('disabled', DIM)],
               indicatorbackground=[('pressed', LINE), ('disabled', PANEL)],
               indicatorforeground=[('disabled', DIM)],
               upperbordercolor=[('disabled', LINE)], lowerbordercolor=[('disabled', LINE)])
    st.configure('P2.TRadiobutton', background=PANEL2)
    st.map('P2.TRadiobutton', background=[('active', PANEL2)])
    st.configure('P2.TCheckbutton', background=PANEL2)
    st.map('P2.TCheckbutton', background=[('active', PANEL2)])
    field = dict(fieldbackground=PANEL2, foreground=TEXT, insertcolor=TEXT, bordercolor=LINE,
                 lightcolor=PANEL2, darkcolor=PANEL2)
    st.configure('TEntry', **field)
    st.map('TEntry', fieldbackground=[('readonly', PANEL), ('disabled', PANEL)], foreground=[('disabled', DIM)],
           bordercolor=[('focus', ACCENT_DARK)], lightcolor=[('focus', PANEL2)], darkcolor=[('focus', PANEL2)],
           background=[('readonly', PANEL)])
    st.configure('TCombobox', background=PANEL2, arrowcolor=TEXT, arrowsize=px(14), **field)
    st.map('TCombobox', fieldbackground=[('readonly', PANEL2), ('disabled', PANEL)],
           foreground=[('disabled', DIM), ('readonly', TEXT)],
           background=[('disabled', PANEL), ('pressed', '#343a4b'), ('active', '#343a4b')],
           arrowcolor=[('disabled', DIM)], bordercolor=[('focus', ACCENT_DARK)],
           lightcolor=[('focus', PANEL2)], darkcolor=[('focus', PANEL2)],
           selectbackground=[('readonly', PANEL2)], selectforeground=[('readonly', TEXT)])
    root.option_add('*TCombobox*Listbox.background', PANEL2)
    root.option_add('*TCombobox*Listbox.foreground', TEXT)
    root.option_add('*TCombobox*Listbox.selectBackground', ACCENT)
    root.option_add('*TCombobox*Listbox.selectForeground', '#1a1a1a')
    root.option_add('*TCombobox*Listbox.font', base)
    st.configure('TSpinbox', background=PANEL2, arrowcolor=TEXT, arrowsize=px(11), **field)
    st.map('TSpinbox', fieldbackground=[('disabled', PANEL)], foreground=[('disabled', DIM)],
           background=[('readonly', PANEL2), ('pressed', '#343a4b'), ('active', '#343a4b')],
           arrowcolor=[('disabled', DIM)], bordercolor=[('focus', ACCENT_DARK)],
           lightcolor=[('focus', PANEL2)], darkcolor=[('focus', PANEL2)])
    line_h = tkfont.Font(root, font=base).metrics('linespace')
    st.configure('Treeview', background=PANEL2, fieldbackground=PANEL2, foreground=TEXT,
                 rowheight=max(px(24), line_h + px(8)), bordercolor=LINE, lightcolor=PANEL2, darkcolor=PANEL2,
                 font=base)
    st.map('Treeview', background=[('disabled', PANEL2), ('selected', ACCENT)],
           foreground=[('disabled', DIM), ('selected', '#1a1a1a')])
    st.configure('Treeview.Heading', background=PANEL, foreground=MUTED, font=font(10, True), relief='flat',
                 bordercolor=LINE, lightcolor=PANEL, darkcolor=PANEL)
    st.map('Treeview.Heading', background=[('active', PANEL2)])
    st.configure('TNotebook', background=PANEL, bordercolor=LINE, lightcolor=PANEL, darkcolor=PANEL)
    st.configure('TNotebook.Tab', background=PANEL2, foreground=MUTED, padding=(px(10), px(5)), bordercolor=LINE,
                 lightcolor=PANEL2, darkcolor=PANEL2)
    st.map('TNotebook.Tab', background=[('selected', PANEL)], foreground=[('selected', ACCENT)],
           lightcolor=[('selected', ACCENT)], padding=[('selected', (px(10), px(5)))])
    st.configure('Horizontal.TProgressbar', background=ACCENT, troughcolor=PANEL2, bordercolor=PANEL2,
                 lightcolor=ACCENT, darkcolor=ACCENT_DARK)
    thumb = '#3d4457'
    for name in ('Vertical.TScrollbar', 'Horizontal.TScrollbar'):
        st.configure(name, background=thumb, troughcolor=PANEL, arrowcolor=MUTED, bordercolor=PANEL,
                     lightcolor=thumb, darkcolor=thumb, gripcount=0, arrowsize=px(12))
        st.map(name, background=[('disabled', PANEL2), ('pressed', ACCENT_DARK), ('active', '#4c546b')],
               lightcolor=[('disabled', PANEL2), ('pressed', ACCENT_DARK), ('active', '#4c546b')],
               darkcolor=[('disabled', PANEL2), ('pressed', ACCENT_DARK), ('active', '#4c546b')],
               arrowcolor=[('disabled', DIM)])
    st.configure('TLabelframe', background=PANEL, bordercolor=LINE)
    st.configure('TLabelframe.Label', background=PANEL, foreground=ACCENT, font=font(10, True))
    st.configure('TSeparator', background=LINE)
    install_mouse_wheel(root)
    return st


class Tooltip(object):
    """滑鼠停在 widget 上 delay 毫秒後顯示說明。text_fn 可以是文字，或是每次顯示時才呼叫的函式。"""

    def __init__(self, widget, text_fn, delay=450):
        self.w = widget
        self.text_fn = text_fn if callable(text_fn) else (lambda: text_fn)
        self.delay = delay
        self.tip = None
        self._job = None
        widget.bind('<Enter>', self._enter, add='+')
        widget.bind('<Leave>', self._leave, add='+')

    def _enter(self, e=None):
        self._job = self.w.after(self.delay, self.show)

    def _leave(self, e=None):
        if self._job:
            self.w.after_cancel(self._job)
            self._job = None
        self.hide()

    def show(self, text=None, x=None, y=None):
        self.hide()
        text = text or self.text_fn()
        if not text:
            return
        if x is None:
            x = self.w.winfo_pointerx() + 14
            y = self.w.winfo_pointery() + 16
        self.tip = tk.Toplevel(self.w)
        self.tip.wm_overrideredirect(True)
        self.tip.configure(bg=LINE)
        lb = WrapTkLabel(self.tip, text=text, wrap_px=px(420), bg='#11131a', fg=TEXT, justify='left', font=font(10),
                         padx=px(10), pady=px(6))
        lb.pack(padx=1, pady=1)
        self.tip.wm_geometry('+%d+%d' % (x, y))

    def hide(self):
        if self.tip is not None:
            try:
                self.tip.destroy()
            except tk.TclError:
                pass
            self.tip = None


class ScrollFrame(ttk.Frame):
    """可以捲動的框，內容放在 .inner（內容比視窗高時才出現捲軸）。"""

    def __init__(self, master, bg=PANEL, inner_style='TFrame', **kw):
        ttk.Frame.__init__(self, master, **kw)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.canvas._scrollframe = self
        self.vsb = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas, style=inner_style)
        self.inner._scrollframe = self
        self.inner.bind('<Configure>', lambda e: self._update())
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor='nw')
        self.canvas.bind('<Configure>', self._on_canvas)
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.canvas.pack(side='left', fill='both', expand=True)
        self._shown = False

    def _on_canvas(self, e):
        self.canvas.itemconfigure(self._win, width=e.width)
        self._update()

    def _update(self):
        """內容大小變了：更新可捲動範圍，需要時才顯示捲軸。"""
        self.canvas.configure(scrollregion=self.canvas.bbox('all'))
        need = self.inner.winfo_reqheight() > self.canvas.winfo_height() + 2
        if need and not self._shown:
            self.vsb.pack(side='right', fill='y', before=self.canvas)
            self._shown = True
        elif not need and self._shown:
            self.vsb.pack_forget()
            self.canvas.yview_moveto(0)
            self._shown = False

    def scroll(self, units):
        """捲動（正數往下）。滑鼠滾輪由 install_mouse_wheel 統一處理後呼叫這裡。"""
        if self._shown:
            self.canvas.yview_scroll(units, 'units')


def install_mouse_wheel(root):
    """滑鼠滾輪：捲動游標底下的 ScrollFrame（清單、文字框自己會捲，不重複處理）。"""
    def target(e):
        try:
            w = root.winfo_containing(e.x_root, e.y_root)
        except (tk.TclError, KeyError):
            return None
        while w is not None:
            if isinstance(w, (tk.Text, tk.Listbox, ttk.Treeview)):
                return None
            sf = getattr(w, '_scrollframe', None)
            if sf is not None:
                return sf
            w = w.master
        return None

    def wheel(e):
        sf = target(e)
        if sf is not None:
            d = e.delta
            if abs(d) >= 120:
                sf.scroll(int(-d / 120) * 3)
            elif d:
                sf.scroll(-1 if d > 0 else 1)

    def up(e):
        sf = target(e)
        if sf is not None:
            sf.scroll(-3)

    def down(e):
        sf = target(e)
        if sf is not None:
            sf.scroll(3)
    root.bind_all('<MouseWheel>', wheel, add='+')
    root.bind_all('<Button-4>', up, add='+')
    root.bind_all('<Button-5>', down, add='+')

    # 下拉選單、數字框：滾輪不要偷偷改掉選擇（例如捲動頁面時誤套旋鈕組合），改成捲動頁面
    def wrap(fn):
        def h(e):
            fn(e)
            return 'break'
        return h
    for cls in ('TCombobox', 'TSpinbox'):
        root.bind_class(cls, '<MouseWheel>', wrap(wheel))
        root.bind_class(cls, '<Button-4>', wrap(up))
        root.bind_class(cls, '<Button-5>', wrap(down))


def segmented(master, options, var, command=None, style_bg=PANEL):
    """一排像分頁的按鈕。options = [(值, 文字)]。"""
    fr = ttk.Frame(master)
    btns = {}

    def refresh(*_):
        for v, b in btns.items():
            b.configure(style='SegOn.TButton' if var.get() == v else 'Seg.TButton')

    def choose(v):
        var.set(v)
        refresh()
        if command:
            command(v)

    for v, t in options:
        b = ttk.Button(fr, text=t, style='Seg.TButton', command=lambda v=v: choose(v))
        b.pack(side='left', padx=(0, 2))
        btns[v] = b
    fr.refresh = refresh
    refresh()
    return fr


# ------------------------------------------------------------------ 中文換行
# Tk 只會在半形空白處換行，一長串中文會被「硬切」，常常把數字或英文字切成兩半（例如「20」「56 年」）。
# 這裡自己算換行：中文字之間都可以換行，英文字和數字不拆開，逗號句號不放在行首，左括號不放在行尾。
_NO_START = set('，。、；：！？）」』】〉》〕…—～·／,.;:!?)]}％’”')
_NO_END = set('（「『【〈《〔‘“([{')
_SPACES = ' \u00a0'
_W_CACHE = {}
_FONTS = {}


def _font_obj(widget, spec):
    """字型描述 → tkinter 的 Font 物件（量文字寬度用，有快取）。"""
    key = str(spec) or 'TkDefaultFont'
    f = _FONTS.get(key)
    if f is None:
        try:
            if key in tkfont.names(widget):
                f = tkfont.nametofont(key)
            else:
                f = tkfont.Font(root=widget, font=spec)
        except tk.TclError:
            f = tkfont.nametofont('TkDefaultFont')
        _FONTS[key] = f
    return f, key


def _measure(f, key, s):
    """量一段文字的寬度（像素），有快取：換行時同樣的字會量很多次。"""
    k = (key, s)
    w = _W_CACHE.get(k)
    if w is None:
        if len(_W_CACHE) > 50000:
            _W_CACHE.clear()
        w = _W_CACHE[k] = f.measure(s)
    return w


def _segments(par):
    """把一段文字切成「中間不能換行」的小段（每段結尾就是可以換行的地方）。"""
    segs = []
    cur = ''
    prev = ''
    for ch in par:
        if cur:
            if prev in _SPACES:
                brk = ch not in _SPACES
            elif ch in _SPACES or ch in _NO_START or prev in _NO_END:
                brk = False
            else:
                brk = ord(prev) >= 0x2E80 or ord(ch) >= 0x2E80
            if brk:
                segs.append(cur)
                cur = ''
        cur += ch
        prev = ch
    if cur:
        segs.append(cur)
    return segs


def smart_wrap(text, fontobj, width, key=''):
    """依字型和寬度（像素）換行，回傳加好換行符號的文字。原本的換行（\\n）會保留。"""
    width = max(20, int(width))
    out = []
    for par in str(text).replace('\u00a0', ' ').split('\n'):
        line, lw = '', 0
        for seg in _segments(par):
            core = seg.rstrip(' ')
            sw = _measure(fontobj, key, seg)
            cw = _measure(fontobj, key, core) if core != seg else sw
            if line and lw + cw > width:
                out.append(line.rstrip(' '))
                line, lw = '', 0
            if not line and cw > width:          # 一段就比一整行還長（很長的英文或路徑）：只好逐字拆
                for ch in seg:
                    w = _measure(fontobj, key, ch)
                    if line and lw + w > width:
                        out.append(line.rstrip(' '))
                        line, lw = '', 0
                    line += ch
                    lw += w
                continue
            line += seg
            lw += sw
        out.append(line.rstrip(' '))
    return '\n'.join(out)


def _stretched(lb):
    """這個 Label 是不是被拉滿（pack fill='x' 或 grid sticky='ew'）。只有拉滿的才跟著版面寬度換行。"""
    try:
        mgr = lb.winfo_manager()
        if mgr == 'pack':
            return lb.pack_info().get('fill') in ('x', 'both')
        if mgr == 'grid':
            st = lb.grid_info().get('sticky', '')
            return 'e' in st and 'w' in st
    except tk.TclError:
        pass
    return False


class _SmartWrap:
    """讓 Label 用 smart_wrap 換行，寬度跟著版面走（只在 Label 被拉滿時才調整，避免越縮越窄）。
    之後用 configure(text=...) 改文字也會自動重新換行。"""
    _sw_ready = False

    def _sw_setup(self, text, width_px, margin):
        self._sw_raw = '' if text is None else str(text)
        self._sw_w = width_px
        self._sw_margin = margin
        self._sw_ready = True
        self._sw_apply()
        self.bind('<Configure>', self._sw_conf, add='+')

    def _sw_font(self):
        spec = ''
        try:
            spec = str(super().cget('font'))
        except tk.TclError:
            spec = ''
        if not spec:
            try:
                spec = str(ttk.Style(self).lookup(str(super().cget('style')) or 'TLabel', 'font'))
            except tk.TclError:
                spec = ''
        return _font_obj(self, spec or 'TkDefaultFont')

    def _sw_apply(self):
        f, key = self._sw_font()
        super().configure(text=smart_wrap(self._sw_raw, f, self._sw_w, key), wraplength=0)

    def _sw_conf(self, e):
        if e.width > 50 and _stretched(self):
            want = e.width - px(self._sw_margin)
            if abs(want - self._sw_w) > 2:
                self._sw_w = want
                self._sw_apply()

    def configure(self, cnf=None, **kw):
        if not self._sw_ready:
            return super().configure(cnf, **kw)
        if isinstance(cnf, dict):
            kw = dict(cnf, **kw)
            cnf = None
        if cnf is not None or not kw:
            return super().configure(cnf, **kw)
        kw.pop('wraplength', None)              # 換行寬度由這裡管
        rewrap = 'text' in kw or 'font' in kw or 'style' in kw
        if 'text' in kw:
            t = kw.pop('text')
            self._sw_raw = '' if t is None else str(t)
        r = super().configure(**kw) if kw else None
        if rewrap:
            self._sw_apply()
        return r

    config = configure

    def cget(self, key):
        if self._sw_ready and key == 'text':
            return self._sw_raw
        return super().cget(key)

    __getitem__ = cget


class WrapLabel(_SmartWrap, ttk.Label):
    """會自動換行的 ttk 文字。width＝初始寬度（大約幾個中文字）。"""

    def __init__(self, master, text='', width=60, margin=8, **kw):
        kw.pop('wraplength', None)
        kw.setdefault('justify', 'left')
        ttk.Label.__init__(self, master, text='', **kw)
        self._sw_setup(text, px(width * 9), margin)


class WrapTkLabel(_SmartWrap, tk.Label):
    """會自動換行的 tk 文字（可以直接設 fg、bg）。wrap_px＝初始換行寬度（像素）。"""

    def __init__(self, master, text='', wrap_px=None, margin=8, **kw):
        kw.pop('wraplength', None)
        kw.setdefault('justify', 'left')
        tk.Label.__init__(self, master, text='', **kw)
        self._sw_setup(text, wrap_px or px(400), margin)


def wrap_label(master, text, style='Muted.TLabel', width=60, **kw):
    """會自動換行的文字。width 是初始寬度（字數），之後跟著版面寬度調整。
    一定要用 pack(fill='x') 或 grid(sticky='ew') 放，寬度才會跟著外框變。"""
    return WrapLabel(master, text=text, style=style, width=width, **kw)


def fit_width(lb, margin=8):
    """讓一般 Label 的換行寬度跟著它實際的寬度走（只在 Label 被拉滿時才調整，避免越縮越窄）。
    WrapLabel／WrapTkLabel 自己會處理，這裡就不再重複。"""
    if getattr(lb, '_sw_ready', False):
        return lb

    def stretched():
        return _stretched(lb)

    def fit(e):
        if e.width > 50 and stretched():
            want = e.width - px(margin)
            try:
                cur = int(float(str(lb.cget('wraplength')) or 0))
            except (ValueError, tk.TclError):
                cur = 0
            if abs(cur - want) > 2:
                lb.configure(wraplength=want)
    lb.bind('<Configure>', fit, add='+')
    return lb


def color_mix(c1, c2, t):
    """兩個 '#rrggbb' 顏色混合，t=0 是 c1、t=1 是 c2。"""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return '#%02x%02x%02x' % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
