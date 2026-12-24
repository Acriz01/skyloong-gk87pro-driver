"""主視窗：左側選單、上方連線狀態、背景工作執行緒。

App 是整個介面的中心，每一頁都拿得到它（page.app），常用的東西：
  app.store            使用者資料（store.Store）
  app.model            目前的鍵盤型號（models.Model）
  app.session          鍵盤連線（device.Session；沒連線時是 None）
  app.screen_session   螢幕連線（screen.ScreenSession；沒連線時是 None）
  app.worker.run(...)  在背景做事（和 USB 溝通一定要在背景做，否則畫面會卡住）
  app.toast(文字)      狀態列顯示一行訊息
  app.log(文字)        寫進「診斷」頁和「執行記錄.txt」
  app.hw()             旋鈕裝在哪、螢幕有沒有裝

想加一個新的頁面：寫一個 class（參考 pages.Page），再加到 _build() 裡的 page_specs。
"""
import copy
import datetime
import os
import queue
import sys
import threading
import time
import traceback
import tkinter as tk
from tkinter import ttk, messagebox

from .. import APP_NAME, APP_VERSION
from .. import builder
from .. import device as D
from .. import hidio
from .. import lighting
from .. import models
from .. import protocol as P
from .. import store as S
from ..mock import SimBackend, SimKeyboard
from . import theme as T
from ..i18n import _t, LANG, LANGS

DEFAULT_MODEL = 656802035      # 還沒連過鍵盤時，畫面先用這個型號的資料
WATCH_MS = 3000                # 自動連線：每隔幾毫秒看一次鍵盤有沒有接上
AUTO_TRIES = 3                 # 鍵盤接著卻連不上時最多自動試幾次（之後要拔線重插或按「連線」）


class Worker(object):
    """在背景執行和鍵盤溝通的工作，避免畫面卡住。

    用法：app.worker.run(工作, 成功時, 失敗時, 進度)
      工作(progress)     在背景執行緒跑；要回報進度就呼叫 progress(…)，回傳值會交給「成功時」
      成功時(結果)        回到畫面執行緒才呼叫，可以放心更新畫面
      失敗時(例外, 追蹤)  同上
    tkinter 只能在主執行緒操作畫面，所以背景的結果都先放進 self.ui 佇列，由 _poll() 每 40 毫秒取出執行。
    一次只跑一個工作；busy 為 True 時介面會請使用者稍等。"""

    def __init__(self, root):
        self.root = root
        self.jobs = queue.Queue()
        self.ui = queue.Queue()
        self.cancel = threading.Event()      # 按「取消傳送」或關閉程式時設定，正在跑的工作會停下來
        t = threading.Thread(target=self._loop, name='worker', daemon=True)
        t.start()
        self._poll()

    @property
    def busy(self):
        """有工作在跑或在排隊（一排進去就算，連點兩下按鈕也不會重複執行）。"""
        return self.jobs.unfinished_tasks > 0

    def _loop(self):
        while True:
            fn, done, err, prog = self.jobs.get()
            try:
                res = fn(lambda *a: self.ui.put(('progress', prog, a)) if prog else None)
                self.ui.put(('done', done, (res,)))
            except Exception as e:  # noqa
                tb = traceback.format_exc()
                self.ui.put(('error', err, (e, tb)))
            finally:
                self.jobs.task_done()

    def _poll(self):
        try:
            while True:
                kind, cb, args = self.ui.get_nowait()
                if cb:
                    try:
                        cb(*args)
                    except Exception:  # noqa
                        try:
                            self.root.report_callback_exception(*sys.exc_info())
                        except Exception:  # noqa
                            traceback.print_exc()
        except queue.Empty:
            pass
        self._job = self.root.after(40, self._poll)

    def run(self, fn, on_done=None, on_error=None, on_progress=None):
        """排一個背景工作（說明見 class 開頭）。"""
        if not self.busy:
            self.cancel.clear()             # 上一次的取消不要影響這一次
        self.jobs.put((fn, on_done, on_error, on_progress))

    def post(self, cb, *args):
        """從背景執行緒請畫面執行緒呼叫 cb(*args)（例如鍵盤主動通知切層時）。"""
        self.ui.put(('call', cb, args))


class App(object):
    """主視窗。start_sim=True 時開啟後自動連模擬鍵盤（模擬模式啟動用）。"""

    def __init__(self, root, start_sim=False):
        self.root = root
        T.setup_style(root)
        root.title('%s  v%s' % (APP_NAME, APP_VERSION))
        self._fit_window()
        self.restart = False            # 換語言時是 True：關閉後重新載入
        self.closed = False
        self.store = S.Store()
        self._conn = None               # 目前這次連線的記號，用來忽略舊連線晚到的通知
        self.lib = lighting.Library(self.store.effects_dir)
        self.lib.load_user_effects()
        self.worker = Worker(root)
        self.session = None
        self.screen_session = None      # 螢幕（拔下來接線時）
        self.screen_sim = False
        self.sim = False
        self.backend_name = ''
        self.log_lines = []
        self.dev_info = None
        self.live_mode = None
        mid = self.store.settings.get('model', DEFAULT_MODEL)
        self.model = models.get_model(mid) or models.get_model(DEFAULT_MODEL)
        self._build()
        prev = root.__dict__.get('report_callback_exception')

        def on_tk_error(exc, val, tb):
            self._on_tk_error(exc, val, tb)
            if prev:
                prev(exc, val, tb)
        root.report_callback_exception = on_tk_error
        self.show_page('home')
        self.store.on_problem = self._store_problem
        for m in self.store.problems:
            self._store_problem(m)
        root.protocol('WM_DELETE_WINDOW', self.on_close)
        self._auto_left = AUTO_TRIES
        self._auto_hold = start_sim     # 模擬模式啟動時不要自動去連真的鍵盤，按過「連線」才開始
        self._scanning = False
        self._usb_lock = threading.Lock()   # 找裝置和連線不要同時進行
        self._watch_be = None               # 自動連線用的 USB 存取方式（(選擇, 後端)，不用每次重新載入）
        if start_sim:
            root.after(300, lambda: self.connect(sim=True))
        self._watch_job = root.after(500, self._watch)

    # ------------------------------------------------------------ 版面
    def _fit_window(self):
        """視窗大小跟著螢幕走：小筆電（1366×768）或 150% 縮放也放得下。"""
        root = self.root
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w = min(T.px(1360), sw - T.px(40))
        h = min(T.px(860), sh - T.px(90))
        root.geometry('%dx%d+%d+%d' % (w, h, max(0, (sw - w) // 2), max(0, (sh - h) // 3)))
        root.minsize(min(T.px(1040), w), min(T.px(600), h))

    def _build(self):
        """建立上方列、狀態列、左側選單。各頁面等第一次打開時才建立（show_page）。"""
        top = tk.Frame(self.root, bg=T.BG)
        top.pack(side='top', fill='x')
        tk.Label(top, text='GK87 Pro', bg=T.BG, fg=T.ACCENT, font=T.font(16, True)).pack(side='left', padx=(18, 6),
                                                                                       pady=10)
        tk.Label(top, text=_t('專用驅動（非官方）'), bg=T.BG, fg=T.MUTED, font=T.font(10)).pack(side='left', pady=(6, 0))
        self.conn_dot = tk.Label(top, text='●', bg=T.BG, fg=T.DIM, font=T.font(13))
        self.conn_dot.pack(side='left', padx=(26, 4))
        self.conn_text = tk.Label(top, text=_t('尚未連線'), bg=T.BG, fg=T.TEXT, font=T.font(10))
        self.conn_text.pack(side='left')
        self.btn_sim = ttk.Button(top, text=_t('模擬鍵盤'), command=lambda: self.connect(sim=True))
        self.btn_sim.pack(side='right', padx=(4, 16), pady=8)
        self.btn_conn = ttk.Button(top, text=_t('連線'), style='Accent.TButton', command=self.connect)
        self.btn_conn.pack(side='right', padx=4, pady=8)
        self.layer_live = tk.Label(top, text='', bg=T.BG, fg=T.MUTED, font=T.font(10))
        self.layer_live.pack(side='right', padx=12)

        # 狀態列先放（放在最下面），視窗再小也不會被擠掉
        bot = tk.Frame(self.root, bg=T.BG)
        bot.pack(side='bottom', fill='x')
        self.prog = ttk.Progressbar(bot, length=T.px(260), mode='determinate')
        self.prog.pack(side='right', padx=T.px(16), pady=T.px(4))
        # 傳圖片時才會出現（show_cancel）
        self.btn_cancel = ttk.Button(bot, text=_t('取消傳送'), style='Danger.TButton', command=self._cancel_clicked)
        self.status = tk.Label(bot, text='', bg=T.BG, fg=T.MUTED, font=T.font(10), anchor='w')
        self.status.pack(side='left', fill='x', expand=True, padx=T.px(16), pady=T.px(4))

        body = tk.Frame(self.root, bg=T.BG)
        body.pack(fill='both', expand=True)
        nav = tk.Frame(body, bg=T.BG, width=T.px(170))
        nav.pack(side='left', fill='y')
        self.nav_btns = {}
        from . import pages
        from . import screen_page
        from . import keytest_page
        self.pages_mod = pages
        # 左側選單：(代碼, 按鈕文字, 頁面類別)。要新增頁面就加在這裡
        self.page_specs = [
            ('home', _t('首頁'), pages.HomePage), ('keys', _t('按鍵設定'), pages.KeysPage), ('knobs', _t('旋鈕'), pages.KnobsPage),
            ('macros', _t('巨集'), pages.MacrosPage), ('lights', _t('燈光'), pages.LightsPage),
            ('screen', _t('螢幕'), screen_page.ScreenPage), ('keytest', _t('鍵盤測試'), keytest_page.KeyTestPage),
            ('manual', _t('功能說明'), pages.ManualPage), ('backup', _t('備份與匯入'), pages.BackupPage),
            ('diag', _t('診斷'), pages.DiagPage),
        ]
        for key, title, _ in self.page_specs:
            b = ttk.Button(nav, text=title, style='Nav.TButton', command=lambda k=key: self.show_page(k))
            b.pack(fill='x', padx=6, pady=1)
            self.nav_btns[key] = b
        tk.Label(nav, text='v%s' % APP_VERSION, bg=T.BG, fg=T.DIM, font=T.font(9)).pack(side='bottom', pady=8)
        names = [n for _, n in LANGS]
        self.lang_cb = ttk.Combobox(nav, state='readonly', values=names, width=11)
        self.lang_cb.current([k for k, _ in LANGS].index(LANG))
        self.lang_cb.pack(side='bottom', padx=T.px(8))
        self.lang_cb.bind('<<ComboboxSelected>>', lambda e: self.set_language(LANGS[self.lang_cb.current()][0]))
        tk.Label(nav, text='語言 / Language', bg=T.BG, fg=T.DIM, font=T.font(9)).pack(side='bottom', pady=(0, 2))
        self.main = tk.Frame(body, bg=T.BG)
        self.main.pack(side='left', fill='both', expand=True, padx=(0, 10), pady=(0, 6))
        self.pages = {}
        self.current = None

        self._toast_job = None

    def show_page(self, key):
        """切換到某一頁。頁面有 on_show／on_hide 方法的話，會在顯示、隱藏時呼叫。"""
        if key not in self.pages:
            cls = dict((k, c) for k, _, c in self.page_specs)[key]
            self.pages[key] = cls(self.main, self)
        if self.current is not None:
            self.pages[self.current].pack_forget()
            if hasattr(self.pages[self.current], 'on_hide'):
                self.pages[self.current].on_hide()
        self.current = key
        self.pages[key].pack(fill='both', expand=True)
        for k, b in self.nav_btns.items():
            b.configure(style='NavOn.TButton' if k == key else 'Nav.TButton')
        if hasattr(self.pages[key], 'on_show'):
            self.pages[key].on_show()

    # ------------------------------------------------------------ 硬體設定（旋鈕、螢幕）
    def hw(self):
        """{'knobs': 裝了旋鈕的位置（集合；None = 還沒設定）, 'screen': 螢幕有沒有裝}"""
        st = self.store.settings
        k = st.get('knobs_installed')
        return {'knobs': set(k) if isinstance(k, list) else None, 'screen': bool(st.get('screen_installed', True))}

    def set_hw(self, knobs='keep', screen=None):
        """改硬體設定並重畫所有頁面。knobs='keep' 代表旋鈕不變。"""
        st = self.store.settings
        if knobs != 'keep':
            st['knobs_installed'] = sorted(knobs) if knobs is not None else None
        if screen is not None:
            st['screen_installed'] = bool(screen)
        self.store.save_settings()
        self.refresh_all()

    def show_help(self, section):
        """打開「功能說明」並捲到某一段（各頁的「這頁的說明」按鈕用）。"""
        self.show_page('manual')
        try:
            self.pages['manual'].goto(section)
        except Exception:  # noqa
            pass

    def refresh_all(self):
        """連線狀態、型號或硬體設定改變後，通知每一頁（頁面的 on_model_changed），再重新顯示目前這頁（on_show）。"""
        for p in self.pages.values():
            if hasattr(p, 'on_model_changed'):
                p.on_model_changed()
        if self.current and hasattr(self.pages[self.current], 'on_show'):
            self.pages[self.current].on_show()

    # ------------------------------------------------------------ 訊息
    def _store_problem(self, msg):
        """設定檔壞掉之類的問題：記錄並用紅字提醒。"""
        self.log(msg)
        self.toast(msg, 'bad', 30000)

    def _on_tk_error(self, exc, val, tb):
        """介面裡的錯誤：記到「診斷」頁和使用者資料夾的「錯誤記錄.txt」，狀態列用紅字提醒。"""
        text = ''.join(traceback.format_exception(exc, val, tb))
        self.log(_t('程式錯誤：%s') % text.strip())
        try:
            p = os.path.join(self.store.root, '錯誤記錄.txt')
            if os.path.exists(p) and os.path.getsize(p) > 512 * 1024:
                os.replace(p, p + '.old')
            with open(p, 'a', encoding='utf-8') as f:
                f.write('==== %s\n%s\n' % (datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'), text))
        except Exception:  # noqa
            pass
        try:
            self.toast(_t('程式發生錯誤：%s（詳細內容在「診斷」頁）') % val, 'bad', 15000)
        except Exception:  # noqa
            pass

    def toast(self, text, kind='info', ms=6000):
        """狀態列顯示一行訊息，ms 毫秒後消失。kind：info／ok（綠）／warn（橘）／bad（紅）。"""
        color = {'info': T.TEXT, 'ok': T.OK, 'warn': T.WARN, 'bad': T.BAD}.get(kind, T.TEXT)
        self.status.configure(text=text, fg=color)
        if self._toast_job:
            self.root.after_cancel(self._toast_job)
        self._toast_job = self.root.after(ms, lambda: self.status.configure(text='', fg=T.MUTED))

    def log(self, msg):
        """記一行到「診斷」頁和「執行記錄.txt」。任何執行緒都可以呼叫。"""
        line = '%s  %s' % (datetime.datetime.now().strftime('%H:%M:%S'), msg)
        self._log_file(line)
        self.log_lines.append(line)
        if len(self.log_lines) > 3000:
            del self.log_lines[:1000]
        p = self.pages.get('diag')
        if p is not None:
            self.worker.post(p.append_log, line)

    def _log_file(self, line):
        """同一份記錄也存到使用者資料夾的「執行記錄.txt」，出問題時可以直接把這個檔案給人看。超過 1 MB 會換新檔。"""
        try:
            lock = self.__dict__.setdefault('_log_lock', threading.Lock())
            with lock:
                p = os.path.join(self.store.root, '執行記錄.txt')
                if os.path.exists(p) and os.path.getsize(p) > 1024 * 1024:
                    os.replace(p, os.path.join(self.store.root, '執行記錄（舊）.txt'))
                with open(p, 'a', encoding='utf-8') as f:
                    if not getattr(self, '_log_started', False):
                        self._log_started = True
                        f.write(_t('\n===== %s 開始執行 =====\n') % datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
                    f.write(line + '\n')
        except Exception:  # noqa
            pass

    def show_cancel(self, on):
        """狀態列的「取消傳送」按鈕：傳圖片時顯示，傳完收起來。"""
        if on and not self.btn_cancel.winfo_manager():
            self.btn_cancel.state(['!disabled'])
            self.btn_cancel.pack(side='right', padx=(0, T.px(4)), before=self.status)
        elif not on:
            self.btn_cancel.pack_forget()

    def _cancel_clicked(self):
        self.worker.cancel.set()
        self.btn_cancel.state(['disabled'])

    def set_progress(self, done, total):
        self.prog.configure(maximum=max(total, 1), value=done)

    # ------------------------------------------------------------ 連線
    def choose_backend(self):
        """依「診斷」頁的選擇（預設自動）挑 USB 存取方式。"""
        pref = self.store.settings.get('backend', 'auto')
        backs = hidio.available_backends()
        if pref != 'auto':
            for name, be, err in backs:
                if name == pref and be is not None:
                    return be
        for name, be, err in backs:
            if be is not None:
                return be
        return None

    def auto_connect_on(self):
        return bool(self.store.settings.get('auto_connect', True))

    def set_auto_connect(self, on):
        """首頁「自動連線」的開關。"""
        self.store.settings['auto_connect'] = bool(on)
        self.store.save_settings()
        self._auto_left = AUTO_TRIES
        if on:
            self._auto_hold = False

    def _watch(self):
        """自動連線：沒連線時每 3 秒看一次鍵盤有沒有接上（只列出 USB 裝置，不送任何東西），接上就連線。"""
        self._watch_job = self.root.after(WATCH_MS, self._watch)
        if (not self.auto_connect_on() or self._auto_hold or self._scanning or self.session is not None
                or self.worker.busy):
            return
        pref = self.store.settings.get('backend', 'auto')
        if self._watch_be is None or self._watch_be[0] != pref:
            self._watch_be = (pref, self.choose_backend())
        be = self._watch_be[1]
        if be is None:
            return
        self._scanning = True

        def scan():
            try:
                with self._usb_lock:
                    found = bool(D.find_keyboards(be)[0])
            except Exception:  # noqa
                found = False
            self.worker.post(self._watched, be, found)
        threading.Thread(target=scan, name='watch', daemon=True).start()

    def _watched(self, be, found):
        """_watch 找完的結果。"""
        self._scanning = False
        if not found:
            self._auto_left = AUTO_TRIES        # 拔掉過，下次接上重新開始試
            return
        if (self._auto_left <= 0 or self.session is not None or self.worker.busy or self._auto_hold
                or not self.auto_connect_on()):
            return
        self._auto_left -= 1
        self.connect(auto_be=be)

    def connect(self, sim=False, auto_be=None):
        """連線鍵盤（sim=True 連模擬鍵盤）。型號不在支援清單時只能看、不能寫。
        auto_be＝自動連線時用的後端；自動連線失敗不跳視窗，只顯示在上方。"""
        if self.worker.busy:
            self.toast(_t('正在處理上一個動作，請稍等'), 'warn')
            return
        self.disconnect(quiet=True)
        self._auto_hold = sim
        if auto_be is None:
            self._auto_left = AUTO_TRIES
        if auto_be is not None:
            be = auto_be
        elif sim:
            # 模擬成目前正在編輯的型號，按鍵配置才會和自己的鍵盤一樣
            be = SimBackend(SimKeyboard(model=self.model.id, fwid=models.FWIDS[self.model.id]))
        else:
            be = self.choose_backend()
            if be is None:
                messagebox.showerror(_t('無法存取 USB'),
                                     _t('這台電腦上找不到可以存取 USB HID 的方式。\n'
                                     '請執行資料夾裡的「安裝USB套件（選用）.bat」安裝 hidapi 後再試。'))
                return
        self.conn_text.configure(text=_t('連線中…'))
        self.conn_dot.configure(fg=T.WARN)
        self.log(_t('開始連線（%s）') % _t(be.name))

        conn = self._conn = object()

        def job(progress):
            with self._usb_lock:
                s = D.open_keyboard(be, log=self.log,
                                    on_event=lambda k, v: self.worker.post(self._on_event, k, v, conn))
            try:
                cols, rows = s.read_matrix()
            except Exception:
                s.close()
                raise
            return s, cols, rows

        def done(res):
            s, cols, rows = res
            self.session = s
            self.sim = self.store.sim = sim
            self.backend_name = be.name
            info = s.probe_info
            mid = info['ModelID']
            m = models.get_model(mid)
            self.dev_info = dict(info, cols=cols, rows=rows, supported=m is not None)
            if m is None:
                messagebox.showwarning(_t('型號不在支援清單'),
                                       _t('連到的鍵盤型號編號是 %s。\n\n本程式只內建 GK87 Pro 系列的按鍵資料，'
                                       '為了安全，這個型號只能看資訊、不能寫入。') % mid)
            else:
                self.model = m
                if not sim:
                    self.store.settings['model'] = m.id
                    self.store.save_settings()
            self.conn_dot.configure(fg=T.OK if not sim else T.CYAN)
            self.conn_text.configure(text=_t('%s%s　韌體 %s') % (_t('（模擬）') if sim else '', m.name if m else _t('型號 %s') % mid,
                                                            P.version_text(info['FWVersion'])))
            self.btn_conn.configure(text=_t('重新連線'))
            self.toast(_t('已連線：%s') % (m.name if m else mid), 'ok')
            self.refresh_all()

        def err(e, tb):
            self.conn_dot.configure(fg=T.BAD)
            self.conn_text.configure(text=_t('連線失敗'))
            self.log(_t('連線失敗：%s') % e)
            if auto_be is None:
                messagebox.showerror(_t('連線失敗'), str(e))
            elif self._auto_left <= 0:
                self.conn_text.configure(text=_t('自動連線失敗，按「連線」看原因'))

        self.worker.run(job, done, err)

    def disconnect(self, quiet=False):
        """中斷鍵盤連線。quiet=True 時不更新畫面（例如重新連線前）。"""
        if self.session is not None:
            try:
                self.session.close()
            except Exception:
                pass
        self.session = None
        self.dev_info = None
        self.live_mode = None
        self.sim = self.store.sim = False
        self.layer_live.configure(text='')
        if not quiet:
            self.conn_dot.configure(fg=T.DIM)
            self.conn_text.configure(text=_t('尚未連線'))
            self.refresh_all()

    def _on_event(self, kind, value, conn=None):
        """鍵盤主動送來的通知：'mode'＝使用者在鍵盤上切了層、'disconnected'＝線被拔掉。"""
        if conn is not self._conn:
            return                      # 上一次連線的通知，和現在的連線無關
        if kind == 'mode':
            self.live_mode = value
            self.layer_live.configure(text=_t('鍵盤目前：%s') % S.LAYER_TITLES.get(value, P.MODE_NAMES.get(value, value)))
            p = self.pages.get('home')
            if p is not None:
                p.on_show()
        elif kind == 'disconnected':
            self.disconnect()
            self.toast(_t('鍵盤連線中斷了（拔線或切到無線？）'), 'bad')

    def can_write(self):
        """現在能不能寫入（有連線、型號支援、沒有其他工作在跑）；不能時會告訴使用者原因。"""
        if self.session is None:
            messagebox.showinfo(_t('尚未連線'), _t('要先連線鍵盤（或按「模擬鍵盤」試用）才能寫入。\n\n'
                                       '沒有連線時一樣可以先改設定，改好再連線寫入。'))
            return False
        if not (self.dev_info or {}).get('supported'):
            messagebox.showwarning(_t('不能寫入'), _t('這把鍵盤的型號不在支援清單裡，為了安全不寫入。'))
            return False
        if self.worker.busy:
            self.toast(_t('正在處理上一個動作，請稍等'), 'warn')
            return False
        return True

    def macro_lookup(self, guid):
        """給 builder 用：GUID → 巨集動作清單。"""
        return self.store.macro_tasks(guid)

    def le_lookup(self, guid):
        """給 builder 用：GUID → 燈效 JSON。"""
        return self.lib.get(guid)

    def fix_missing_effects(self, mode, prof):
        """設定用到這台電腦沒有的燈效時（例如從附有原廠燈效的舊版升級），問使用者要不要改用內建燈效。可以繼續寫入就回傳 True。"""
        fixed = copy.deepcopy(prof)
        n = self.lib.repair(fixed, self.model.default_profile(mode))
        if not n:
            return True
        if not messagebox.askyesno(_t('缺少燈效'), _t('這一層用到 %d 個這台電腦沒有的燈效，多半是原廠燈效（本程式沒有附）。\n\n'
                                                  '要改用內建燈效嗎？改之前會先備份。\n\n想保留原廠燈效就按「否」，先到「備份與匯入」→'
                                                  '「只匯入原廠燈效」，再回來寫入。') % n):
            return False
        self.store.backup(self.model, mode, prof)
        prof.clear()
        prof.update(fixed)
        self.store.save_profile(self.model, mode, prof)
        self.refresh_all()
        return True

    def write_layer(self, mode, on_done=None):
        """寫入一整層（按鍵＋Fn 層＋巨集＋燈效）。"""
        if not self.can_write():
            return
        prof = self.store.profile(self.model, mode)
        if not self.fix_missing_effects(mode, prof):
            return
        try:
            pk = builder.build_layer_packets(prof, self.dev_info['cols'], self.dev_info['rows'], self.macro_lookup,
                                             self.le_lookup)
        except builder.BuildError as e:
            messagebox.showerror(_t('設定有問題，還沒寫入'), str(e))
            return
        first = ''
        if self.store.written_state(self.model, mode, prof)[0] == 'never':
            first = (_t('\n\n注意：這一層還沒用本程式寫入過。鍵盤沒辦法把設定讀回電腦，所以鍵盤裡這一層現在的設定'
                     '（包括你用官方驅動改過的鍵，例如把沒裝旋鈕的位置改成 Delete）會被畫面上的設定整個取代。'
                     '如果你用官方驅動改過、而且還沒匯入，建議先按「否」，到「備份與匯入」→「從官方驅動匯入」，'
                     '或在「按鍵設定」把那些鍵改好再寫入。已經匯入或確認過，就按「是」。'))
        if not messagebox.askyesno(_t('寫入鍵盤'),
                                   _t('要把「%s」寫進鍵盤嗎？\n\n會送出 %d 個封包（約 %d 秒），期間請不要拔線。\n'
                                   '寫入前會自動備份目前的設定。%s')
                                   % (S.LAYER_TITLES[mode], len(pk), max(2, len(pk) // 25), first),
                                   icon='warning' if first else 'question'):
            return
        if self.session is None:        # 確認視窗還開著時，線被拔掉了
            self.toast(_t('鍵盤連線中斷了，還沒寫入'), 'bad')
            return
        self.store.backup(self.model, mode, prof)
        model, fp = self.model, S.fingerprint(prof, self.store.macro_tasks)
        self.store.mark_writing(model, mode)
        sess = self.session
        self.log(_t('開始寫入 %s，共 %d 包') % (S.LAYER_TITLES[mode], len(pk)))

        def job(progress):
            return sess.write_layer(prof, self.macro_lookup, self.le_lookup,
                                    progress=lambda i, n, d: progress(i, n, d), cancel=self.worker.cancel)

        def prog(i, n, d):
            self.set_progress(i, n)
            self.status.configure(text=_t('寫入中 %d／%d：%s') % (i, n, d), fg=T.TEXT)

        def done(n):
            self.store.mark_written(model, mode, prof, fp)
            self.set_progress(0, 1)
            if mode != P.MODE_STANDARD:
                self.live_mode = mode
                self.layer_live.configure(text=_t('鍵盤目前：%s') % S.LAYER_TITLES[mode])
            self.toast(_t('寫入完成：%s（%d 包）。%s') % (S.LAYER_TITLES[mode], n,
                                                 _t('鍵盤已切到這一層。') if mode != P.MODE_STANDARD else
                                                 _t('在標準層按 Fn+- 可切換剛寫入的燈效。')), 'ok', 12000)
            self.log(_t('寫入完成'))
            if on_done:
                on_done()
            self.refresh_all()

        def err(e, tb):
            self.set_progress(0, 1)
            self.log(_t('寫入失敗：%s\n%s') % (e, tb))
            self.toast(_t('寫入失敗'), 'bad')
            messagebox.showerror(_t('寫入失敗'), _t('%s\n\n鍵盤上這一層可能只寫了一半，請重新寫入一次。'
                                         '如果一直失敗，請到「診斷」頁看記錄。') % e)
            self.refresh_all()

        self.worker.run(job, done, err, prog)

    def switch_layer(self, mode):
        """讓鍵盤切到某一層（首頁的「讓鍵盤切換到」按鈕）。"""
        if self.session is None:
            self.toast(_t('要先連線'), 'warn')
            return
        if self.worker.busy:
            self.toast(_t('正在處理上一個動作，請稍等'), 'warn')
            return
        sess = self.session

        def done(r):
            self.live_mode = mode
            self.layer_live.configure(text=_t('鍵盤目前：%s') % S.LAYER_TITLES[mode])
            self.toast(_t('已切換到 %s') % S.LAYER_TITLES[mode], 'ok')
            self.refresh_all()

        self.worker.run(lambda p: sess.change_mode(mode), done,
                        lambda e, tb: messagebox.showerror(_t('切換失敗'), str(e)))

    def set_language(self, lang):
        """換介面語言：存起來，關掉視窗再重新載入整個程式（文字在載入時就建立好了，不能只改畫面）。"""
        if lang == LANG:
            return
        old = self.store.settings.get('language')
        self.store.settings['language'] = lang
        self.store.save_settings()
        os.environ.pop('GK87_LANG', None)
        self.restart = True
        self.on_close()
        if not self.closed:                 # 使用者按了取消（例如巨集還沒儲存、正在寫入）
            self.restart = False
            self.store.settings['language'] = old
            self.store.save_settings()
            self.lang_cb.current([k for k, _ in LANGS].index(LANG))

    def on_close(self):
        """關閉視窗：先停掉各頁的背景動作（例如鍵盤測試的按鍵接收），再關掉鍵盤和螢幕的連線。"""
        for p in self.pages.values():
            if hasattr(p, 'confirm_close') and not p.confirm_close():
                return
        if self.worker.busy:
            if not messagebox.askyesno(_t('還在處理中'), _t('正在寫入鍵盤、傳圖片或連線，現在關掉可能只寫了一半，'
                                                 '下次要重新寫入。\n\n確定要關掉嗎？'),
                                       icon='warning', default='no'):
                return
            self.worker.cancel.set()
            end = time.time() + 3.0
            while self.worker.busy and time.time() < end:      # 等它在兩包之間停下來，再關連線
                time.sleep(0.05)
        for p in self.pages.values():
            if hasattr(p, 'shutdown'):
                try:
                    p.shutdown()
                except Exception:  # noqa
                    pass
        self.closed = True
        for job in (self._watch_job, self.worker._job):      # 視窗關掉後不要再觸發
            self.root.after_cancel(job)
        if self.worker.busy:            # 還停不下來：不要硬關使用中的連線，程式結束時 Windows 會收掉
            self.root.destroy()
            return
        self.disconnect(quiet=True)
        if self.screen_session is not None:
            try:
                self.screen_session.close()
            except Exception:  # noqa
                pass
        self.root.destroy()


def main(argv=None):
    """程式進入點（run_gk87pro.pyw 呼叫）。參數 --sim：開啟後自動連模擬鍵盤。
    回傳 True 代表使用者換了語言，要重新載入程式再開一次。"""
    argv = argv if argv is not None else sys.argv[1:]
    T.enable_dpi_awareness()      # 要在建立視窗之前呼叫，字才不會糊
    root = tk.Tk()
    try:
        here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        ico = os.path.join(here, 'resources', 'icon.png')
        if os.path.exists(ico):
            root.iconphoto(True, tk.PhotoImage(file=ico))
    except tk.TclError:
        pass
    app = App(root, start_sim='--sim' in argv)
    root.mainloop()
    return app.restart
