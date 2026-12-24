"""「螢幕」頁：不用拆螢幕的按鍵操作說明，以及接線後的對時、傳圖、月曆卡片。

左欄是說明（不用接線也能看），右欄是接線後才能用的工具卡片。
和螢幕溝通的部分都在 gk87tool/screen.py，圖片處理在 screenimg.py；這裡只負責畫面和按鈕。
所有 USB 動作都丟給 app.worker 在背景做，做完的結果如果是新的連線（螢幕重新開機後重連），
用 _adopt() 換上去；失敗時用 _lost() 檢查連線是不是斷了。
這一頁的設定（自動對時、12／24 小時制、亮度、月曆選項）存在 settings.json 的 screen_* 欄位。
"""
import datetime
import io
import os
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from .. import screen as SC
from .. import screenimg as SI
from ..mock import SimBackend, SimScreen
from . import theme as T
from ..i18n import _t, LANG

# 左欄「不用拆螢幕，用鍵盤就能做」的內容（來自說明書）
KEYBOARD_OPS = [
    (_t('Fn + `（數字 1 左邊那顆）短按'), _t('切換「圖片」和「時鐘狀態畫面」')),
    (_t('Fn + ` 長按'), _t('螢幕開／關')),
    (_t('Fn + 選單鍵 長按 3 秒'), _t('進入／離開螢幕選單（選單鍵在右 Alt 和右 Ctrl 中間）')),
    (_t('選單裡 ↑ ↓ ← →'), _t('移動游標')),
    (_t('選單裡 Enter／Backspace'), _t('確定／返回')),
]

# 左欄「螢幕選單裡有什麼」（從螢幕韌體的文字推測）
MENU_ITEMS = [
    ('Date&Time', _t('日期與時間：設定年月日、時分；12H／24H Format 選 12 或 24 小時制')),
    ('BackBright', _t('背光亮度（Bright）：覺得螢幕太亮就調這裡，這是真正的亮度')),
    ('Theme&Style', _t('主題：default、Hero of Sparta（斯巴達）、Fox（狐狸）；play interval：圖片輪播間隔')),
    ('Language', _t('系統語言（system Language），至少有 English')),
    ('Reset', _t('重設螢幕設定（會再問一次 sure）')),
]

# 月曆卡片可以選的強調色
ACCENTS = [(_t('金色'), '#e8b443'), (_t('藍色'), '#5b9cf0'), (_t('綠色'), '#5fbf7f'), (_t('白色'), '#d0d0d0'), (_t('紅色'), '#e05d5d')]


class ScreenPage(ttk.Frame):
    """螢幕頁。picked_*＝選好、轉換好的圖片；cal_*＝產生好的月曆卡片（data 是檔案內容，info 是說明）。"""

    def __init__(self, master, app):
        ttk.Frame.__init__(self, master, style='Bg.TFrame')
        self.app = app
        self._anim = None
        self._photo = None
        self._gif = None
        self._gif_index = 0
        self.picked_path = None
        self.picked_data = None
        self.picked_info = None
        self.cal_data = None
        self.cal_info = None
        self._bj = None

        h = ttk.Frame(self, style='Bg.TFrame')
        h.pack(fill='x', pady=(4, 6))
        ttk.Label(h, text=_t('螢幕'), style='BigTitle.TLabel').pack(side='left')
        ttk.Label(h, text=_t('彩屏模組：時鐘、月曆、圖片、亮度'), style='BgMuted.TLabel').pack(side='left', padx=14,
                                                                                    pady=(6, 0))
        ttk.Button(h, text=_t('這頁的說明'), command=lambda: app.show_help(_t('螢幕（彩屏模組）'))).pack(side='right')

        body = ttk.Frame(self, style='Bg.TFrame')
        body.pack(fill='both', expand=True)
        # 左：不用拆螢幕就能做的事（固定寬度）
        left = T.ScrollFrame(body, bg=T.PANEL, style='Card.TFrame', width=T.px(390))
        left.pack(side='left', fill='y')
        left.pack_propagate(False)
        self._build_info(left.inner)
        # 右：接線之後的工具
        right = T.ScrollFrame(body, bg=T.BG, inner_style='Bg.TFrame', style='Bg.TFrame')
        right.pack(side='left', fill='both', expand=True, padx=(T.px(8), 0))
        self.right_sf = right
        self._build_tools(right.inner)
        self.refresh()

    # ------------------------------------------------------------ 左欄
    def _build_info(self, p):
        """左欄：按鍵操作、螢幕選單、為什麼要拆螢幕、時鐘與月曆、不要太亮。"""
        pad = ttk.Frame(p, padding=T.px(12))
        pad.pack(fill='both', expand=True)
        ttk.Label(pad, text=_t('不用拆螢幕，用鍵盤就能做'), style='Section.TLabel').pack(anchor='w')
        for k, v in KEYBOARD_OPS:
            r = ttk.Frame(pad)
            r.pack(fill='x', pady=(4, 0))
            ttk.Label(r, text=k, style='TLabel', font=T.font(10, True)).pack(anchor='w')
            T.wrap_label(r, v, width=40).pack(anchor='w', fill='x')
        ttk.Label(pad, text=_t('螢幕選單裡有什麼'), style='Section.TLabel').pack(anchor='w', pady=(12, 0))
        for k, v in MENU_ITEMS:
            r = ttk.Frame(pad)
            r.pack(fill='x', pady=(4, 0))
            ttk.Label(r, text=k, style='TLabel', font=T.font(10, True)).pack(anchor='w')
            T.wrap_label(r, v, width=40).pack(anchor='w', fill='x')
        T.wrap_label(pad, _t('選單內容是從螢幕韌體（1.8 版）裡的英文字讀出來推測的，'
                          '舊版韌體可能少幾項，實際以螢幕顯示為準。另外還有手速統計畫面：'
                          'APS（每秒按鍵數）、APM（每分鐘）、KEY N（總按鍵數）、APS 曲線。'), width=40).pack(
            anchor='w', fill='x', pady=(8, 0))
        ttk.Label(pad, text=_t('為什麼換圖要拆螢幕'), style='Section.TLabel').pack(anchor='w', pady=(12, 0))
        T.wrap_label(pad, _t('螢幕和鍵盤之間的觸點，最可能只負責兩件事：鍵盤供電給螢幕，'
                          '以及鍵盤把電量、連線方式、大小寫和你按的鍵（給選單操作和手速統計用）傳給螢幕。'
                          '電腦的資料不會經過觸點送進螢幕：官方鍵盤驅動沒有任何送給螢幕的指令，'
                          '官方教學影片也寫明要把螢幕拔下來、用線單獨接電腦。'
                          '所以「傳圖片」一定要接線；對時可以接線時順便做，也可以直接在螢幕選單裡設定。'),
                     width=40).pack(anchor='w', fill='x')
        ttk.Label(pad, text=_t('想要時鐘＋日曆（像手環）'), style='Section.TLabel').pack(anchor='w', pady=(12, 0))
        T.wrap_label(pad, _t('時鐘畫面是螢幕韌體自己畫的（時間、日期、電量、連線），換主題就是換樣式。'
                          '月曆可以用右邊「月曆卡片」做成一張圖，按「只放月曆」傳進去（可以加農曆和節日），'
                          '平常按 Fn+` 在「時鐘」和「月曆」之間切換。'
                          '螢幕只有「圖片」和「時鐘」兩種畫面，沒辦法多加第三頁；'
                          '時鐘的顏色也是螢幕自己的程式決定的，本程式改不了，只能換選單裡的 3 種主題或調低背光。'),
                     width=40).pack(anchor='w', fill='x')
        ttk.Label(pad, text=_t('不要太亮'), style='Section.TLabel').pack(anchor='w', pady=(12, 0))
        T.wrap_label(pad, _t('1. 螢幕選單 → BackBright 調低背光（最有效）。\n'
                          '2. 傳圖片、月曆時把「畫面亮度」調低，深色畫面發的光比較少。\n'
                          '3. 月曆卡片本來就是黑底。'), width=40).pack(anchor='w', fill='x')

    # ------------------------------------------------------------ 右欄
    def _card(self, parent, title):
        """右欄的一張卡片（標題＋內容框）。"""
        c = ttk.Frame(parent, style='Card.TFrame', padding=T.px(14))
        c.pack(fill='x', pady=(0, T.px(8)))
        ttk.Label(c, text=title, style='Section.TLabel').pack(anchor='w')
        return c

    def _build_tools(self, p):
        """右欄：連線、時鐘、傳圖片、月曆卡片、清空。"""
        # 連線
        c = self._card(p, _t('接線後連線（螢幕拔下來，用它附的線接電腦）'))
        self.st_lb = T.WrapTkLabel(c, text='', wrap_px=T.px(520), bg=T.PANEL, fg=T.MUTED, font=T.font(10), anchor='w')
        self.st_lb.pack(anchor='w', fill='x', pady=(4, 4))
        T.fit_width(self.st_lb)
        r = ttk.Frame(c)
        r.pack(anchor='w', fill='x')
        ttk.Button(r, text=_t('尋找並連線螢幕'), style='Accent.TButton', command=self.connect).pack(side='left')
        ttk.Button(r, text=_t('模擬螢幕（測試用）'), command=lambda: self.connect(sim=True)).pack(side='left', padx=6)
        ttk.Button(r, text=_t('中斷連線'), command=self.user_disconnect).pack(side='left')
        self.auto_sync = tk.IntVar(value=1 if self.app.store.settings.get('screen_auto_sync', True) else 0)
        ttk.Checkbutton(c, text=_t('連上時自動對時（官方工具也會這樣做）'), variable=self.auto_sync,
                        command=self._save_settings).pack(anchor='w', pady=(6, 0))

        # 時鐘
        c = self._card(p, _t('時鐘'))
        r = ttk.Frame(c)
        r.pack(anchor='w', pady=(4, 0))
        self.h24 = tk.IntVar(value=1 if self.app.store.settings.get('screen_24h', True) else 0)
        ttk.Radiobutton(r, text=_t('24 小時制'), variable=self.h24, value=1, command=self._save_settings).pack(side='left')
        ttk.Radiobutton(r, text=_t('12 小時制'), variable=self.h24, value=0, command=self._save_settings).pack(
            side='left', padx=10)
        r2 = ttk.Frame(c)
        r2.pack(anchor='w', pady=(6, 0))
        self.btn_sync = ttk.Button(r2, text=_t('對時（用電腦的時間）'), command=self.sync_time)
        self.btn_sync.pack(side='left')
        self.btn_toggle = ttk.Button(r2, text=_t('切換畫面（圖片／時鐘）'), command=self.toggle)
        self.btn_toggle.pack(side='left', padx=6)
        T.wrap_label(c, _t('螢幕有自己的時鐘。鍵盤在有線模式拔掉線時，螢幕可能會跟著斷電，時間就要重設：'
                        '接線後按「對時」，或不拆螢幕直接在螢幕選單 Date&Time 裡設定。'), width=70).pack(
            anchor='w', fill='x', pady=(6, 0))

        # 傳圖片
        c = self._card(p, _t('傳圖片／GIF 動畫'))
        r = ttk.Frame(c)
        r.pack(fill='x', pady=(4, 0))
        ttk.Button(r, text=_t('選圖片或 GIF…'), command=self.pick).pack(side='left')
        self.pick_lb = tk.Label(r, text=_t('還沒選'), bg=T.PANEL, fg=T.MUTED, font=T.font(10), anchor='w')
        self.pick_lb.pack(side='left', padx=8, fill='x', expand=True)
        row = ttk.Frame(c)
        row.pack(fill='x', pady=(8, 0))
        self.prev = tk.Canvas(row, width=T.px(320), height=T.px(240), bg='#000000', highlightthickness=1,
                              highlightbackground=T.LINE)
        self.prev.pack(side='left', anchor='n')
        opt = ttk.Frame(row)
        opt.pack(side='left', fill='both', expand=True, padx=(T.px(12), 0))
        ttk.Label(opt, text=_t('放法'), style='TLabel').pack(anchor='w')
        self.fit = tk.StringVar(value='cover')
        ttk.Radiobutton(opt, text=_t('填滿（多的裁掉）'), variable=self.fit, value='cover',
                        command=self.reconvert).pack(anchor='w')
        ttk.Radiobutton(opt, text=_t('完整放入（空白補黑）'), variable=self.fit, value='contain',
                        command=self.reconvert).pack(anchor='w')
        ttk.Label(opt, text=_t('畫面亮度'), style='TLabel').pack(anchor='w', pady=(8, 0))
        self.bright = tk.IntVar(value=int(self.app.store.settings.get('screen_bright', 70)))
        self.bright_lb = ttk.Label(opt, text='', style='Muted.TLabel')
        self.bright_lb.pack(anchor='w')
        ttk.Scale(opt, from_=20, to=100, variable=self.bright, orient='horizontal',
                  command=lambda v: self._bright_changed()).pack(fill='x')
        ttk.Label(opt, text=_t('GIF 速度'), style='TLabel').pack(anchor='w', pady=(8, 0))
        self.speed = tk.StringVar(value='1')
        sp = ttk.Frame(opt)
        sp.pack(anchor='w')
        for v, t in (('0.5', _t('慢一半')), ('1', _t('原速')), ('1.5', _t('快一點')), ('2', _t('兩倍'))):
            ttk.Radiobutton(sp, text=t, variable=self.speed, value=v, command=self.reconvert).pack(side='left')
        self.info_lb = T.WrapTkLabel(c, text='', wrap_px=T.px(520), bg=T.PANEL, fg=T.MUTED, font=T.font(10),
                                     anchor='w')
        self.info_lb.pack(anchor='w', fill='x', pady=(6, 0))
        T.fit_width(self.info_lb)
        r = ttk.Frame(c)
        r.pack(anchor='w', pady=(6, 0))
        self.btn_send_only = ttk.Button(r, text=_t('只放這張（固定顯示）'), style='Accent.TButton',
                                        command=lambda: self.send_picked(only=True))
        self.btn_send_only.pack(side='left')
        self.btn_send = ttk.Button(r, text=_t('加進輪播'), command=self.send_picked)
        self.btn_send.pack(side='left', padx=(6, 0))
        ttk.Button(r, text=_t('另存成檔案…'), command=lambda: self.save_file(self.picked_data, self.picked_info)).pack(
            side='left', padx=6)
        T.wrap_label(c, _t('螢幕的「圖片畫面」會把裡面所有圖片輪流播放：GIF 播完一輪就換下一張（實測）。'
                        '「只放這張」會先清空、再只放這一張，圖片畫面就固定顯示它；'
                        '「加進輪播」則是多加一張，和原本的圖片輪流。沒有 Pillow 套件時只能傳原檔（不能裁切、調暗）。'),
                     width=70).pack(anchor='w', fill='x', pady=(6, 0))

        # 月曆
        c = self._card(p, _t('月曆卡片（深色，像手環的日曆）'))
        row = ttk.Frame(c)
        row.pack(fill='x', pady=(6, 0))
        self.cal_prev = tk.Canvas(row, width=T.px(320), height=T.px(240), bg='#000000', highlightthickness=1,
                                  highlightbackground=T.LINE)
        self.cal_prev.pack(side='left', anchor='n')
        opt = ttk.Frame(row)
        opt.pack(side='left', fill='both', expand=True, padx=(T.px(12), 0))
        self.cal_month = tk.IntVar(value=0)
        ttk.Radiobutton(opt, text=_t('這個月'), variable=self.cal_month, value=0, command=self.make_calendar).pack(
            anchor='w')
        ttk.Radiobutton(opt, text=_t('下個月'), variable=self.cal_month, value=1, command=self.make_calendar).pack(
            anchor='w')
        self.cal_today = tk.IntVar(value=0)
        ttk.Checkbutton(opt, text=_t('標出今天（隔天就不準）'), variable=self.cal_today,
                        command=self.make_calendar).pack(anchor='w', pady=(6, 0))
        self.cal_monday = tk.IntVar(value=1 if self.app.store.settings.get('screen_cal_monday', False) else 0)
        ttk.Checkbutton(opt, text=_t('一週從星期一開始'), variable=self.cal_monday,
                        command=self._cal_opt).pack(anchor='w')
        self.cal_lunar = tk.IntVar(value=1 if self.app.store.settings.get('screen_cal_lunar', LANG != 'en') else 0)
        ttk.Checkbutton(opt, text=_t('顯示農曆和傳統節日'), variable=self.cal_lunar,
                        command=self._cal_opt).pack(anchor='w')
        ttk.Label(opt, text=_t('顏色'), style='TLabel').pack(anchor='w', pady=(6, 0))
        self.cal_color = tk.StringVar(value=ACCENTS[0][1])
        cr = ttk.Frame(opt)
        cr.pack(anchor='w')
        for i, (n, col) in enumerate(ACCENTS):
            b = tk.Label(cr, text=n, bg=col, fg='#111', font=T.font(9), cursor='hand2', padx=T.px(4))
            b.grid(row=i // 3, column=i % 3, padx=1, pady=1, sticky='ew')
            b.bind('<Button-1>', lambda e, col=col: (self.cal_color.set(col), self.make_calendar()))
        ttk.Label(opt, text=_t('（亮度跟上面「畫面亮度」一樣）'), style='Muted.TLabel').pack(anchor='w', pady=(6, 0))
        r = ttk.Frame(c)
        r.pack(anchor='w', pady=(6, 0))
        self.btn_cal_only = ttk.Button(r, text=_t('只放月曆（固定顯示）'), style='Accent.TButton',
                                       command=lambda: self.send_calendar(only=True))
        self.btn_cal_only.pack(side='left')
        self.btn_cal = ttk.Button(r, text=_t('加進輪播'), command=self.send_calendar)
        self.btn_cal.pack(side='left', padx=(6, 0))
        ttk.Button(r, text=_t('另存成檔案…'), command=lambda: self.save_file(self.cal_data, self.cal_info)).pack(
            side='left', padx=6)
        T.wrap_label(c, _t('想要「按 Fn+` 就在時鐘和月曆之間切換、月曆一直停著」：按「只放月曆」。'
                        '它會先清空螢幕裡的圖片（包括原本的 GIF），只留月曆。'
                        '用「加進輪播」的話，月曆會和原本的 GIF 輪流出現，靜態圖停留多久由螢幕選單的 play interval 決定。'
                        '不標今天的話，整個月都能用，每個月換一次就好。今天的日期在時鐘畫面上本來就看得到。'
                        '農曆支援 1979～2056 年（超出範圍就只畫國曆）；節日只標春節、元宵、端午、七夕、中元、中秋、'
                        '重陽、除夕這些依農曆固定的日子，國定假日每年會調整，所以不標。'
                        '1.7 吋的小螢幕字太小，不畫農曆。'),
                     width=70).pack(anchor='w', fill='x', pady=(6, 0))

        # 清空
        c = self._card(p, _t('清空螢幕裡的圖片'))
        r = ttk.Frame(c)
        r.pack(anchor='w', pady=(4, 0))
        self.btn_fmt = ttk.Button(r, text=_t('清空所有圖片…'), style='Danger.TButton', command=self.format_all)
        self.btn_fmt.pack(side='left')
        T.wrap_label(c, _t('和官方工具的「格式化」一樣，會刪掉你傳進去的所有圖片。'
                        '「升級螢幕韌體」本程式不提供（送錯會讓螢幕開不了機），需要時請用官方工具。'),
                     width=70).pack(anchor='w', fill='x', pady=(6, 0))

    # ------------------------------------------------------------ 狀態
    def _save_settings(self):
        """把這一頁的選項存進 settings.json。"""
        st = self.app.store.settings
        st['screen_auto_sync'] = bool(self.auto_sync.get())
        st['screen_24h'] = bool(self.h24.get())
        st['screen_bright'] = int(self.bright.get())
        if hasattr(self, 'cal_lunar'):
            st['screen_cal_lunar'] = bool(self.cal_lunar.get())
            st['screen_cal_monday'] = bool(self.cal_monday.get())
        self.app.store.save_settings()

    def _cal_opt(self):
        """月曆選項改變：存起來並重畫月曆。"""
        self._save_settings()
        self.make_calendar()

    def on_show(self):
        self.refresh()
        if self.cal_data is None:
            self.make_calendar()

    def on_hide(self):
        self._stop_anim()

    def refresh(self):
        """依連線狀態更新文字和按鈕（沒連線時傳送類按鈕停用）。"""
        s = self.app.screen_session
        if s is None:
            self.st_lb.configure(text=T.nb(_t('還沒連線。螢幕要從鍵盤上拔下來、用它附的線接到電腦，'
                                           '再按「尋找並連線螢幕」。如果官方螢幕工具開著，請先關掉。')), fg=T.MUTED)
        else:
            self.st_lb.configure(text=T.nb(_t('已連線：%s%s（%d×%d），版本 %s')
                                           % (_t('（模擬）') if self.app.screen_sim else '', s.name, s.size[0],
                                              s.size[1], s.version or '?')), fg=T.OK)
        state = ['!disabled'] if s is not None else ['disabled']
        for b in (self.btn_sync, self.btn_toggle, self.btn_send, self.btn_send_only, self.btn_cal, self.btn_cal_only,
                  self.btn_fmt):
            b.state(state)
        self._bright_changed(update=False)
        if not SI.available():
            self.info_lb.configure(text=_t('沒有 Pillow 套件：可以傳原檔，但不能自動裁切和調暗。'
                                        '執行「安裝USB套件（選用）.bat」就會一起裝好。'), fg=T.WARN)

    def _bright_changed(self, update=True):
        """亮度滑桿移動：更新文字，停 0.35 秒沒動才重新轉換（拖曳時不會一直重算）。"""
        v = int(float(self.bright.get()))
        self.bright_lb.configure(text=_t('%d%%（越低越暗）') % v)
        if update:
            if getattr(self, '_bj', None):
                self.after_cancel(self._bj)
            self._bj = self.after(350, self._bright_apply)

    def _bright_apply(self):
        self._bj = None
        self._save_settings()
        self.reconvert()
        self.make_calendar()

    def size(self):
        """螢幕解析度：連線時用螢幕回報的，沒連線時用上次記下的（預設 320×240）。"""
        s = self.app.screen_session
        return s.size if s is not None else tuple(self.app.store.settings.get('screen_size', (320, 240)))

    # ------------------------------------------------------------ 連線
    def connect(self, sim=False):
        """尋找並連線螢幕（sim=True 用模擬螢幕）；勾了自動對時就順便對時。"""
        if self.app.worker.busy:
            self.app.toast(_t('正在處理上一個動作，請稍等'), 'warn')
            return
        self.disconnect(quiet=True)
        if sim:
            scr = SimScreen()
            scr.reboot_on_format = True          # 和真的螢幕一樣：清空後會重新開機
            be = SimBackend(screen=scr)
        else:
            be = self.app.choose_backend()
            if be is None:
                messagebox.showerror(_t('無法存取 USB'), _t('這台電腦上找不到可以存取 USB 的方式，請先執行「安裝USB套件（選用）.bat」。'))
                return
        auto = bool(self.auto_sync.get())
        h24 = bool(self.h24.get())
        self.app.log(_t('開始尋找螢幕（%s）') % _t(be.name))

        def job(progress):
            s = SC.open_screen(be, log=self.app.log)
            if auto:
                s.sync_time(h24)
            return s

        def done(s):
            self.app.screen_session = s
            self.app.screen_sim = sim
            self.app.store.settings['screen_size'] = list(s.size)
            self.app.store.save_settings()
            self.app.toast(_t('螢幕已連線：%s，版本 %s%s') % (s.name, s.version, _t('，已對時') if auto else ''), 'ok')
            self.refresh()
            self.reconvert()
            self.make_calendar()

        def err(e, tb):
            self.app.log(_t('螢幕連線失敗：%s') % e)
            messagebox.showerror(_t('找不到螢幕'), str(e))
            self.refresh()
        self.app.worker.run(job, done, err)

    def user_disconnect(self):
        """「中斷連線」按鈕：正在傳東西時不能中斷。"""
        if self.app.worker.busy:
            self.app.toast(_t('正在處理上一個動作，請等它做完再中斷'), 'warn')
            return
        self.disconnect()

    def disconnect(self, quiet=False):
        """中斷螢幕連線。"""
        s = self.app.screen_session
        if s is not None:
            try:
                s.close()
            except Exception:  # noqa
                pass
        self.app.screen_session = None
        if not quiet:
            self.refresh()

    def _adopt(self, s):
        """背景工作重新連線過的話，換成新的連線。"""
        if isinstance(s, SC.ScreenSession) and s is not self.app.screen_session:
            self.app.screen_session = s
            self.refresh()

    def _lost(self):
        """連線已經斷了（例如螢幕重新開機、線被拔掉）：標成未連線。"""
        s = self.app.screen_session
        if s is not None and not s.alive:
            self.disconnect()

    def _need(self):
        """回傳可以用的螢幕連線；沒連線或正在忙時提醒使用者並回傳 None。"""
        if self.app.screen_session is None:
            self.app.toast(_t('先連線螢幕（拔下來接線後按「尋找並連線螢幕」）'), 'warn')
            return None
        if self.app.worker.busy:
            self.app.toast(_t('正在處理上一個動作，請稍等'), 'warn')
            return None
        return self.app.screen_session

    def sync_time(self):
        """用電腦的時間對時，並套用選的 12／24 小時制。"""
        s = self._need()
        if s is None:
            return
        h24 = bool(self.h24.get())
        def job(p):
            s2 = SC.ensure_alive(s)
            s2.sync_time(h24)
            return s2
        self.app.worker.run(job,
                            lambda r: self.app.toast(_t('已對時（%s 小時制）：%s') % (
                                '24' if h24 else '12', datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')), 'ok')
                            or self._adopt(r),
                            lambda e, tb: (self._lost(), messagebox.showerror(_t('對時失敗'), str(e))))

    def toggle(self):
        """切換圖片／時鐘畫面（和 Fn+` 一樣）。"""
        s = self._need()
        if s is None:
            return
        def job(p):
            s2 = SC.ensure_alive(s)
            s2.toggle_display()
            return s2
        self.app.worker.run(job,
                            lambda r: self.app.toast(_t('已送出「切換畫面」（和 Fn+` 一樣）'), 'ok') or self._adopt(r),
                            lambda e, tb: (self._lost(), messagebox.showerror(_t('切換失敗'), str(e))))

    def format_all(self):
        """清空螢幕裡所有圖片（螢幕會重新開機，程式會自動重新連線）。"""
        s = self._need()
        if s is None:
            return
        if not messagebox.askyesno(_t('清空螢幕圖片'), _t('要刪掉螢幕裡所有圖片嗎？（官方工具的「格式化」）\n\n刪掉後可以再傳新的。')):
            return
        def ok(r):
            self._adopt(r)
            self.app.toast(_t('已清空螢幕裡的圖片（螢幕會自己重新開機一次）'), 'ok')

        def bad(e, tb):
            self._lost()
            messagebox.showerror(_t('清空失敗'), str(e))
        self.app.toast(_t('清空中，螢幕會重新開機，請稍等…'), 'info', 30000)
        self.app.worker.run(lambda p: SC.format_and_reconnect(s), ok, bad)

    # ------------------------------------------------------------ 圖片
    def pick(self):
        """選一個圖片或 GIF 檔。"""
        p = filedialog.askopenfilename(title=_t('選擇圖片或 GIF'), filetypes=[
            (_t('圖片'), '*.gif *.jpg *.jpeg *.png *.bmp *.webp'), (_t('全部'), '*.*')])
        if not p:
            return
        self.picked_path = p
        self.pick_lb.configure(text=os.path.basename(p), fg=T.TEXT)
        self.reconvert()

    def reconvert(self):
        """依目前的裁切方式、亮度、速度重新轉換選好的圖片（沒有 Pillow 時直接用原檔）。"""
        if not self.picked_path:
            return
        self._stop_anim()
        path = self.picked_path
        if not SI.available():
            try:
                with open(path, 'rb') as f:
                    data = f.read()
            except OSError as e:
                messagebox.showerror(_t('讀不到檔案'), str(e))
                return
            notes = SI.check_raw(data)
            self.picked_data = data
            self.picked_info = {'kind': 'raw', 'bytes': len(data)}
            self.info_lb.configure(text=T.nb(_t('原檔 %.0f KB（沒有 Pillow，不轉換）。%s')
                                             % (len(data) / 1024.0, _t('；').join(notes))),
                                   fg=T.WARN if notes else T.MUTED)
            self.prev.delete('all')
            self.prev.create_text(T.px(160), T.px(120), text=_t('沒有 Pillow\n無法預覽'), fill=T.MUTED,
                                  font=T.font(11), justify='center')
            return
        try:
            data, info = SI.convert(path, size=self.size(), fit=self.fit.get(),
                                    brightness=int(float(self.bright.get())) / 100.0, speed=float(self.speed.get()))
        except Exception as e:  # noqa
            messagebox.showerror(_t('無法讀取這張圖'), '%s\n\n%s' % (os.path.basename(path), e))
            return
        self.picked_data, self.picked_info = data, info
        warn = ''
        if len(data) >= SC.MAX_FILE:
            warn = _t('；檔案太大，螢幕裝不下')
        self.info_lb.configure(text=T.nb(SI.describe(info) + warn), fg=T.BAD if warn else T.MUTED)
        if info['kind'] == 'gif':
            self._start_anim(data)
        else:
            self._show(self.prev, info['preview'])

    def _show(self, canvas, img):
        """在預覽框裡顯示一張圖（縮放到框的大小）。"""
        try:
            from PIL import ImageTk
        except Exception:  # noqa
            return
        w, h = int(canvas.cget('width')), int(canvas.cget('height'))
        iw, ih = img.size
        k = min(w / float(iw), h / float(ih))
        if abs(k - 1.0) > 0.01:      # 縮放到預覽框大小（螢幕縮放 150% 時會放大顯示）
            from PIL import Image
            rs = getattr(Image, 'Resampling', Image)
            img = img.resize((max(1, int(iw * k)), max(1, int(ih * k))), rs.BICUBIC if k > 1 else rs.LANCZOS)
        ph = ImageTk.PhotoImage(img)
        canvas.delete('all')
        canvas.create_image(w // 2, h // 2, image=ph)
        canvas._photo = ph            # 留住參照，不然圖會消失

    def _start_anim(self, data):
        """預覽 GIF 動畫（用 Pillow 一格一格播）。"""
        from PIL import Image
        self._gif = Image.open(io.BytesIO(data))
        self._gif_index = 0
        self._tick()

    def _tick(self):
        g = self._gif
        if g is None:
            return
        try:
            g.seek(self._gif_index)
        except EOFError:
            self._gif_index = 0
            g.seek(0)
        self._show(self.prev, g.convert('RGB'))
        d = g.info.get('duration', 100) or 100
        self._gif_index += 1
        self._anim = self.after(max(20, int(d)), self._tick)

    def _stop_anim(self):
        """停止預覽動畫。"""
        if self._anim:
            self.after_cancel(self._anim)
            self._anim = None
        self._gif = None

    def _upload(self, data, what, only=False):
        """only=True：先清空螢幕裡所有圖片，只留這一張（圖片畫面就固定顯示它，不會輪播）。"""
        s = self._need()
        if s is None:
            return
        if not data:
            self.app.toast(_t('還沒有可以傳的檔案'), 'warn')
            return
        try:
            SC.check_file(data)
        except SC.ScreenError as e:
            messagebox.showerror(_t('不能傳這個檔案'), str(e))
            return
        if only and not messagebox.askyesno(
                _t('只放這一張'), _t('會先刪掉螢幕裡所有圖片（包括你原本的 GIF），再只放這張%s。\n\n'
                '這樣按 Fn+` 切到圖片畫面時，就會一直顯示它，不會再和其他圖片輪流。\n'
                '原本的 GIF 之後想放回去，要用電腦裡的原檔再傳一次。\n\n確定嗎？') % what, icon='warning'):
            return
        self.app.log(_t('開始傳%s到螢幕，%d 位元組%s') % (what, len(data), _t('（先清空）') if only else ''))

        def job(progress):
            if only:
                progress(0, len(data))
                return SC.replace_all(s, data, progress=lambda a, b: progress(a, b), cancel=self.app.worker.cancel)
            return SC.upload_one(s, data, progress=lambda a, b: progress(a, b), cancel=self.app.worker.cancel)

        start = []

        def prog(a, b):
            self.app.set_progress(a, b)
            if a == 0:                  # 正在清空，螢幕會重新開機；這段不能取消
                self.app.status.configure(text=_t('清空中，螢幕會重新開機，請稍等…'), fg=T.TEXT)
                return
            if not start:
                start.extend((time.time(), a))
            self.app.show_cancel(True)
            text = _t('取消中…') if self.app.worker.cancel.is_set() else _t('傳送中 %d／%d KB') % (a // 1024, max(1, b // 1024))
            used = time.time() - start[0]
            if used > 2 and a > start[1] and not self.app.worker.cancel.is_set():
                left = int(used * (b - a) / (a - start[1])) + 1      # 用目前的速度估
                text += _t('，大約還要 %s') % (_t('%d 分 %d 秒') % divmod(left, 60) if left >= 60 else _t('%d 秒') % left)
            self.app.status.configure(text=text, fg=T.TEXT)

        def done(r):
            self._adopt(r)
            self.app.show_cancel(False)
            self.app.set_progress(0, 1)
            self.app.toast(_t('%s已傳到螢幕。看不到的話按 Fn+` 切到圖片畫面。') % what, 'ok', 12000)

        def err(e, tb):
            self.app.show_cancel(False)
            self.app.set_progress(0, 1)
            if isinstance(e, SC.ScreenCancelled):
                self._adopt(getattr(e, 'session', None))
                self.app.log(_t('使用者取消傳送'))
                self.app.toast(_t('已取消傳送。%s螢幕如果顯示不正常，請按「清空所有圖片」再重傳。')
                               % (_t('原本的圖片已經清掉了，要再傳一次才有圖。') if only else ''), 'warn', 20000)
                return
            self.app.log(_t('傳圖失敗：%s') % e)
            self.app.toast(_t('傳送失敗'), 'bad')
            msg = str(e)
            self._adopt(getattr(e, 'session', None))     # 清空後重新連上的連線，留著才能直接再傳一次
            self._lost()
            if only:
                msg += _t('\n\n螢幕裡的舊圖片可能已經清掉了。等螢幕畫面恢復正常後，%s按「加進輪播」再傳一次就好。') % (
                    '' if self.app.screen_session is not None else _t('先按「尋找並連線螢幕」，再'))
            msg += _t('\n\n詳細過程記在使用者資料夾的「執行記錄.txt」。')
            messagebox.showerror(_t('傳送失敗'), msg)
        self.app.worker.run(job, done, err, prog)

    def send_picked(self, only=False):
        self._upload(self.picked_data, _t('圖片'), only)

    # ------------------------------------------------------------ 月曆
    def make_calendar(self):
        """依選項產生月曆卡片並顯示預覽。"""
        if not SI.available():
            self.cal_prev.delete('all')
            self.cal_prev.create_text(T.px(160), T.px(120), text=_t('要有 Pillow 套件\n才能做月曆'), fill=T.MUTED,
                                      font=T.font(11), justify='center')
            self.cal_data = None
            return
        t = SI.today()
        y, m = SI.month_shift(t.year, t.month, int(self.cal_month.get()))
        try:
            data, info = SI.calendar_bytes(y, m, size=self.size(), today=t if self.cal_today.get() else None,
                                           monday_first=bool(self.cal_monday.get()), accent=self.cal_color.get(),
                                           brightness=int(float(self.bright.get())) / 100.0,
                                           lunar=bool(self.cal_lunar.get()))
        except Exception as e:  # noqa
            self.app.log(_t('月曆產生失敗：%s') % e)
            return
        self.cal_data, self.cal_info = data, info
        self._show(self.cal_prev, info['preview'])

    def send_calendar(self, only=False):
        self.make_calendar()        # 每次都重畫：程式開著跨到隔天或下個月時，才不會傳到舊的月曆
        self._upload(self.cal_data, _t('月曆'), only)

    # ------------------------------------------------------------ 存檔
    def save_file(self, data, info):
        """把轉換好的圖片或月曆存成檔案（可以拿去用官方工具傳，或自己保存）。"""
        if not data:
            self.app.toast(_t('還沒有可以存的檔案'), 'warn')
            return
        ext = '.gif' if info and info.get('kind') == 'gif' else '.jpg'
        p = filedialog.asksaveasfilename(title=_t('另存成檔案'), defaultextension=ext, initialfile=_t('螢幕圖片') + ext,
                                         filetypes=[(_t('圖片'), '*' + ext)])
        if p:
            with open(p, 'wb') as f:
                f.write(data)
            self.app.toast(_t('已存檔：%s（也可以用官方工具傳這個檔）') % p, 'ok')
