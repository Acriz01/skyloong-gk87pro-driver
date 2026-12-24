"""「鍵盤測試」頁：按下每一顆鍵，看有沒有反應、有沒有連擊（參考 zFrontier 的線上鍵盤測試）。

測試的判斷都在 gk87tool/keytest.py，按鍵接收在 gk87tool/winkeys.py，這裡只負責畫面：
  - 鍵盤圖：沒按過（原色）、按住中（金色）、測過（綠色）、疑似連擊（紅色）、不能在這裡測（灰色）
  - 統計：已測幾項、同時按住幾顆、每分鐘按鍵數、疑似連擊次數
  - 右邊：最後按的鍵與它最近幾次的間隔、還沒測到的鍵、收到但對應不到的按鍵、按鍵記錄

收到的按鍵先放進 self.q，每 15 毫秒整批處理一次（勾子裡不能做太多事，見 winkeys.py）。
這一頁收到的按鍵只顯示在畫面上，不寫進執行記錄、不存檔。
"""
import collections
import datetime
import os
import sys
import tempfile
import tkinter as tk
from tkinter import ttk

from .. import catalog as C
from .. import keytest as KT
from .. import models
from .. import protocol as P
from .. import store as S
from .. import winkeys
from . import theme as T
from .keyboard_canvas import KeyboardCanvas, SCREEN_BLOCK
from ..i18n import _t, LANG

LAYERS = [(P.MODE_STANDARD, _t('標準層')), (P.MODE_LAYER1, _t('板載層 1（Win）')), (P.MODE_LAYER2, _t('板載層 2（Mac）')),
          (P.MODE_LAYER3, _t('板載層 3'))]

# 鍵盤圖的顏色
COL_HELD = '#e8b443'        # 按住中
COL_TESTED = '#2f6b4f'      # 測過
COL_PARTIAL = '#5e5a2c'     # 旋鈕只測了一部分
COL_CHATTER = '#8a2f38'     # 疑似連擊
COL_UNTESTABLE = '#2a2e3a'  # 不能在這裡測
KNOB_SYMBOL = {'left': '◀', 'press': '●', 'right': '▶'}
LOG_LINES = 300


class KeyTestPage(ttk.Frame):
    """鍵盤測試頁。self.tester＝目前的測試（換層、換硬體設定時重建）。"""

    def __init__(self, master, app):
        ttk.Frame.__init__(self, master, style='Bg.TFrame')
        self.app = app
        self.q = collections.deque()
        self.hook = None
        self._poll_job = None
        self._front = True
        self._binds = []
        self._sig = None
        self.tester = None
        self.by_key = {}
        self._click = None
        st = app.store.settings
        self.layer = tk.IntVar(value=int(st.get('tester_layer', app.live_mode or P.MODE_LAYER1)))
        self.sound = tk.IntVar(value=1 if st.get('tester_sound', False) else 0)
        self.block = tk.IntVar(value=1 if st.get('tester_block', True) else 0)
        self.thr = tk.StringVar(value=str(st.get('tester_threshold', KT.DEFAULT_THRESHOLD)))

        h = ttk.Frame(self, style='Bg.TFrame')
        h.pack(fill='x', pady=(4, 6))
        ttk.Label(h, text=_t('鍵盤測試'), style='BigTitle.TLabel').pack(side='left')
        ttk.Button(h, text=_t('這頁的說明'), command=lambda: app.show_help(_t('鍵盤測試'))).pack(side='right')
        ttk.Label(h, text=_t('每一顆鍵按一下，看有沒有反應、會不會連擊'), style='BgMuted.TLabel').pack(
            side='left', padx=14, pady=(6, 0))

        # 上方：選層與選項
        bar = ttk.Frame(self, style='Card.TFrame', padding=(T.px(10), T.px(8)))
        bar.pack(fill='x')
        r1 = ttk.Frame(bar)
        r1.pack(fill='x')
        ttk.Label(r1, text=_t('照這一層的設定對應實體鍵：'), style='Muted.TLabel').pack(side='left')
        self.seg = T.segmented(r1, LAYERS, self.layer, lambda v: self._layer_changed())
        self.seg.pack(side='left', padx=(4, 0))
        self.live_lb = tk.Label(r1, text='', bg=T.PANEL, fg=T.MUTED, font=T.font(10), cursor='hand2')
        self.live_lb.pack(side='left', padx=T.px(10))
        self.live_lb.bind('<Button-1>', lambda e: self._use_live())
        ttk.Button(r1, text=_t('清空結果'), command=self.reset).pack(side='right')
        r2 = ttk.Frame(bar)
        r2.pack(fill='x', pady=(T.px(6), 0))
        ttk.Checkbutton(r2, text=_t('按鍵聲音'), variable=self.sound, command=self._save).pack(side='left')
        self.block_cb = ttk.Checkbutton(r2, text=_t('攔下按鍵（Win 不跳開始功能表、旋鈕不真的改音量）'), variable=self.block,
                                        command=self._block_changed)
        self.block_cb.pack(side='left', padx=T.px(12))
        ttk.Label(r2, text=_t('連擊門檻'), style='Muted.TLabel').pack(side='left', padx=(T.px(12), 4))
        lo, hi = KT.THRESHOLD_RANGE
        cb = ttk.Combobox(r2, textvariable=self.thr, state='readonly', width=5,
                          values=[str(v) for v in range(lo, hi + 1, 5)])
        cb.pack(side='left')
        cb.bind('<<ComboboxSelected>>', lambda e: self._thr_changed())
        ttk.Label(r2, text=_t('毫秒（同一顆鍵兩次按下的間隔比這個短，就標成疑似連擊）'), style='Muted.TLabel').pack(
            side='left', padx=4)
        self.stat_lb = tk.Label(bar, text='', bg=T.PANEL, fg=T.TEXT, font=T.font(11, True), anchor='w')
        self.stat_lb.pack(fill='x', pady=(T.px(8), 0))
        self.mode_lb = T.WrapTkLabel(bar, text='', wrap_px=T.px(900), bg=T.PANEL, fg=T.MUTED, font=T.font(9),
                                     anchor='w')
        self.mode_lb.pack(fill='x')

        # 下方：鍵盤圖＋右邊資訊
        body = ttk.Frame(self, style='Bg.TFrame')
        body.pack(fill='both', expand=True, pady=(T.px(6), 0))
        right = ttk.Frame(body, style='Card.TFrame', padding=T.px(10), width=T.px(360))
        right.pack(side='right', fill='y', padx=(T.px(8), 0))
        right.pack_propagate(False)
        left = ttk.Frame(body, style='Card.TFrame', padding=T.px(6))
        left.pack(side='left', fill='both', expand=True)
        lg = ttk.Frame(left)
        lg.pack(side='bottom', fill='x', pady=(T.px(4), 0))
        for col, txt in ((T.KEY_FACE, _t('還沒按過')), (COL_HELD, _t('按住中')), (COL_TESTED, _t('測過')),
                         (COL_PARTIAL, _t('旋鈕只測了一部分')), (COL_CHATTER, _t('疑似連擊')), (COL_UNTESTABLE, _t('不能在這裡測'))):
            tk.Label(lg, text='  ', bg=col, relief='flat').pack(side='left', padx=(T.px(6), 2))
            ttk.Label(lg, text=txt, style='Muted.TLabel').pack(side='left')
        self.kb = KeyboardCanvas(left, app.model, width=T.px(640), on_click=self._on_click, info_fn=self.key_info,
                                 hw_fn=app.hw)
        self.kb.pack(fill='both', expand=True)

        # 按鍵記錄先放在最下面（先放的會保住自己的高度，上面的說明再長也不會把它擠掉）
        fr = ttk.Frame(right)
        fr.pack(side='bottom', fill='x')
        self.log = tk.Text(fr, bg='#11131a', fg='#cfd3dc', font=T.font(9), wrap='none', borderwidth=0,
                           height=9, padx=T.px(6), pady=T.px(4))
        sb = ttk.Scrollbar(fr, orient='vertical', command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self.log.pack(side='left', fill='both', expand=True)
        self.log.tag_configure('warn', foreground=T.BAD)
        self.log.tag_configure('dim', foreground=T.DIM)
        self.log.configure(state='disabled')
        ttk.Label(right, text=_t('按鍵記錄（只顯示在這裡，不會存檔）'), style='Section.TLabel').pack(
            side='bottom', anchor='w', pady=(T.px(8), 2))
        ttk.Label(right, text=_t('最後按的鍵'), style='Section.TLabel').pack(anchor='w')
        self.last_lb = T.WrapTkLabel(right, text=_t('還沒按任何鍵'), wrap_px=T.px(330), bg=T.PANEL, fg=T.TEXT,
                                     font=T.font(11, True), anchor='w')
        self.last_lb.pack(fill='x')
        self.int_lb = T.WrapTkLabel(right, text='', wrap_px=T.px(330), bg=T.PANEL, fg=T.MUTED, font=T.font(10),
                                    anchor='w')
        self.int_lb.pack(fill='x')
        ttk.Label(right, text=_t('還沒測到'), style='Section.TLabel').pack(anchor='w', pady=(T.px(8), 0))
        self.todo_lb = T.WrapTkLabel(right, text='', wrap_px=T.px(330), bg=T.PANEL, fg=T.MUTED, font=T.font(10),
                                     anchor='w')
        self.todo_lb.pack(fill='x')
        self.other_lb = T.WrapTkLabel(right, text='', wrap_px=T.px(330), bg=T.PANEL, fg=T.WARN, font=T.font(10),
                                      anchor='w')
        self.other_lb.pack(fill='x', pady=(T.px(4), 0))
        self.rebuild(force=True)

    # ------------------------------------------------------------ 建立測試
    def _config(self):
        """目前的設定：層、型號、硬體、那一層的設定內容。任何一個變了就要重建測試。"""
        hw = self.app.hw()
        mode = self.layer.get()
        prof = None if mode == P.MODE_STANDARD else self.app.store.profile(self.app.model, mode)
        fp = S.fingerprint(prof) if prof is not None else ''
        knobs = tuple(sorted(hw['knobs'])) if hw['knobs'] is not None else None
        return (self.app.model.id, mode, knobs, hw['screen'], fp), prof, hw

    def rebuild(self, force=False):
        """依目前的層和硬體設定重新列出要測的項目（會清空結果）。設定沒變時不重建。"""
        sig, prof, hw = self._config()
        if not force and sig == self._sig:
            return
        self._sig = sig
        model = self.app.model
        if prof is None:
            vals = fvals = None
        else:
            vals = {k.logic: S.get_value(prof, k.logic) for k in model.keys}
            fvals = {k.logic: S.get_value(prof, k.logic, True) for k in model.keys}
        items = KT.build_items(model, vals, fvals, knobs=hw['knobs'], screen=hw['screen'],
                               plain=models.plain_key_values())
        try:
            thr = int(self.thr.get())
        except ValueError:
            thr = KT.DEFAULT_THRESHOLD
        self.tester = KT.KeyTester(items, threshold_ms=thr, repeat_sends_up=sys.platform != 'win32')
        self.by_key = {}
        for it in items:
            self.by_key.setdefault(it.key, []).append(it)
        self.kb.model = model
        self._clear_log()
        self.refresh()

    def reset(self):
        """清空結果（不改設定）。"""
        if self.tester:
            self.tester.reset()
        self._clear_log()
        self.refresh()

    # ------------------------------------------------------------ 顯示／隱藏
    def on_show(self):
        """切到這一頁：開始接收按鍵。"""
        self.rebuild()
        self._start_input()
        self.kb.focus_set()
        self._stop_poll()          # 停在這一頁時重新連線也會再呼叫 on_show，先停掉舊的，才不會越疊越多
        self._poll()
        self.refresh()

    def on_hide(self):
        """離開這一頁：停止接收按鍵（拆掉系統層級的接收）。"""
        self._stop_input()
        self._stop_poll()
        self.q.clear()
        if self.tester is not None:
            self.tester.release_all()

    def _stop_poll(self):
        if self._poll_job:
            self.after_cancel(self._poll_job)
            self._poll_job = None

    def _is_front(self):
        """本程式是不是在最前面（切走的時候，按住的鍵要當成放開）。"""
        if self.hook is not None:
            return self.hook.is_front()
        try:
            return self.app.root.focus_displayof() is not None
        except (KeyError, tk.TclError):      # 下拉選單展開時 tkinter 會丟 KeyError，其實還在本程式裡
            return True

    def on_model_changed(self):
        self.kb.model = self.app.model
        if self.winfo_ismapped():
            self.rebuild()

    shutdown = on_hide

    def _start_input(self):
        """優先用 Windows 的系統層級接收；不行就用視窗本身的按鍵事件。"""
        self._stop_input()
        self.mode_text = ''
        if winkeys.KeyHook.available():
            try:
                self.hook = winkeys.KeyHook(self.app.root, self._enqueue, block=bool(self.block.get()))
                self.hook.start()
                self.block_cb.state(['!disabled'])
                self.mode_text = (_t('接收方式：系統層級（Win、選單鍵、Print Screen、音量這類多媒體鍵都收得到）。'
                                  '只有本程式在最前面時才接收；切到別的視窗就完全不經過本程式。'))
                return
            except Exception as e:  # noqa
                self.hook = None
                self.mode_text = _t('系統層級的接收裝不起來（%s），改用視窗按鍵事件。') % e
        top = self.winfo_toplevel()
        self._binds = [('<KeyPress>', top.bind('<KeyPress>', lambda e: self._tk_key(e, True), add='+')),
                       ('<KeyRelease>', top.bind('<KeyRelease>', lambda e: self._tk_key(e, False), add='+'))]
        self.mode_text += (_t('接收方式：視窗按鍵事件（收不到多媒體鍵；Win、Print Screen 可能被系統先攔走）。'
                           '請讓本程式保持在最前面。'))
        self.block_cb.state(['disabled'])

    def _stop_input(self):
        if self.hook is not None:
            try:
                self.hook.stop()
            finally:
                self.hook = None
        top = self.winfo_toplevel()
        for seq, fid in self._binds:
            try:
                top.unbind(seq, fid)
            except tk.TclError:
                pass
        self._binds = []

    def _enqueue(self, vk, down, t, scan, injected):
        """勾子收到按鍵（在勾子裡直接被呼叫，只能放進佇列）。"""
        self.q.append((vk, down, t, scan, injected))

    def _tk_key(self, e, down):
        """視窗按鍵事件（備用的接收方式）。"""
        vk = winkeys.tk_event_to_vk(e)
        if vk is None:
            self._log_line(_t('收到認不得的按鍵（%s）') % (e.keysym or e.keycode), 'dim')
            return 'break'
        self.q.append((vk, down, int(e.time), 0, False))
        return 'break'

    # ------------------------------------------------------------ 處理按鍵
    def _poll(self):
        """每 15 毫秒把佇列裡的按鍵整批處理，再重畫一次。"""
        self._poll_job = self.after(15, self._poll)
        front = self._is_front()
        left = self._front and not front
        self._front = front
        if (not self.q and not left) or self.tester is None:
            self._update_live()
            return
        changed = False
        while self.q:
            vk, down, t, scan, injected = self.q.popleft()
            ev = self.tester.feed(vk, down, t, scan, injected)
            changed = True
            if ev['kind'] == 'down':
                self._log_event(ev)
                if self.sound.get():
                    self._play_click()
            elif ev['kind'] == 'ignored' and down:
                self._log_line(_t('略過：%s（其他軟體送出的，不是鍵盤）') % ev['name'], 'dim')
        if left and self.tester.release_all():
            changed = True
        if changed:
            self.refresh()

    def _log_event(self, ev):
        now = datetime.datetime.now().strftime('%H:%M:%S.%f')[:-3]
        names = _t('、').join(it.label for it in ev['items']) or _t('（對應不到這一層的任何鍵）')
        s = '%s  %s → %s' % (now, ev['name'], names)
        if ev['via_fn']:
            s += _t('（按住 Fn）')
        if ev['interval'] is not None:
            s += _t('  間隔 %d 毫秒') % ev['interval']
        if ev['chatter']:
            s += _t('  ⚠ 疑似連擊')
        self._log_line(s, 'warn' if ev['chatter'] else None)

    def _log_line(self, s, tag=None):
        self.log.configure(state='normal')
        self.log.insert('end', s + '\n', tag or ())
        n = int(self.log.index('end-1c').split('.')[0])
        if n > LOG_LINES:
            self.log.delete('1.0', '%d.0' % (n - LOG_LINES))
        self.log.see('end')
        self.log.configure(state='disabled')

    def _clear_log(self):
        self.log.configure(state='normal')
        self.log.delete('1.0', 'end')
        self.log.configure(state='disabled')

    def _play_click(self):
        """按鍵聲音：Windows 播一個很短的「喀」聲（非同步，不會卡住）；其他系統用提示音。"""
        if sys.platform != 'win32':
            self.bell()
            return
        try:
            import winsound
            if self._click is None:
                self._click = _make_click()
            winsound.PlaySound(self._click, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except Exception:  # noqa
            self.sound.set(0)

    # ------------------------------------------------------------ 畫面
    def key_info(self, key):
        """鍵盤圖每一格要顯示什麼（格式見 keyboard_canvas.py）。"""
        items = self.by_key.get(key)
        if not items or self.tester is None:
            return {'label': key.label, 'main': '', 'fill': '#1d2029', 'text': T.DIM,
                    'tooltip': _t('%s：這個位置現在沒有鍵（例如裝著螢幕）') % key.zh}
        held = set(self.tester.held_items())
        lines = []
        for it in items:
            lines.append(self._item_text(it))
        tip = '\n'.join(lines)
        if any(it in held for it in items):
            return {'label': key.label, 'main': _t('按住'), 'fill': COL_HELD, 'text': '#1a1a1a',
                    'main_color': '#1a1a1a', 'tooltip': tip}
        if any(it.chatter for it in items):
            n = sum(it.chatter for it in items)
            return {'label': key.label, 'main': _t('連擊 %d') % n, 'fill': COL_CHATTER, 'tooltip': tip}
        testable = [it for it in items if it.testable]
        if not testable:
            return {'label': key.label, 'main': _t('不能測'), 'fill': COL_UNTESTABLE, 'text': T.DIM, 'tooltip': tip}
        if items[0].role in ('left', 'right', 'press'):
            sym = ' '.join(KNOB_SYMBOL[it.role] if it.tested else '·' for it in sorted(
                items, key=lambda x: ('left', 'press', 'right').index(x.role)))
            done = all(it.tested for it in testable)
            fill = COL_TESTED if done else (COL_PARTIAL if any(it.tested for it in testable) else None)
            return {'label': key.label, 'main': sym, 'fill': fill, 'tooltip': tip}
        it = testable[0]
        if it.tested:
            return {'label': key.label, 'main': '✓' if it.count == 1 else '×%d' % it.count, 'fill': COL_TESTED,
                    'tooltip': tip}
        return {'label': key.label, 'main': '', 'tooltip': tip}

    def _item_text(self, it):
        """一個項目的說明文字（滑鼠停在鍵上時顯示）。"""
        if it.role == 'fn':
            s = _t('Fn 鍵：Fn 本身不會送任何東西給電腦。按住 Fn 再按別的鍵（例如 Win 層按住 Fn 按 F7～F12），' \
                '收到 Fn 層的功能就代表 Fn 是好的。')
            return s + (_t('（已確認 %d 次）') % it.count if it.count else '')
        fn_name = C.describe(it.value).name if it.value is not None else _t('未知')
        s = _t('%s：這一層是「%s」') % (it.label, fn_name)
        if not it.testable:
            return s + _t('\n  不能在這裡測：') + it.reason
        if it.tested:
            s += _t('\n  按了 %d 次') % it.count
            if it.fn_count:
                s += _t('（其中 %d 次按住 Fn）') % it.fn_count
            if it.intervals:
                s += _t('，最近的間隔 %s 毫秒') % _t('、').join(str(x) for x in list(it.intervals)[-5:])
            if it.min_interval is not None:
                s += _t('，最短 %d 毫秒') % it.min_interval
            if it.chatter:
                s += _t('\n  ⚠ 疑似連擊 %d 次（間隔小於 %d 毫秒）') % (it.chatter, self.tester.threshold)
        else:
            s += _t('\n  還沒測到')
        if it.shared:
            s += _t('\n  注意：還有別的鍵也送出一樣的東西，電腦分不出是哪一顆（換一層再測就分得出來）')
        return s

    def refresh(self):
        """更新統計文字、右邊資訊、鍵盤圖。"""
        t = self.tester
        if t is None:
            return
        self.seg.refresh()
        ok = len([it for it in t.testable_items() if it.tested])
        total = len(t.testable_items())
        chat = sum(it.chatter for it in t.items)
        held = len(t.held)
        self.stat_lb.configure(
            text=_t('已測 %d／%d 項　現在按住 %d 顆（最多同時 %d 顆）　每分鐘 %d 下　疑似連擊 %d 次')
                 % (ok, total, held, t.max_held, t.apm(), chat),
            fg=T.BAD if chat else (T.OK if total and ok == total else T.TEXT))
        self.mode_lb.configure(text=getattr(self, 'mode_text', ''))
        it = t.last_item
        if it is not None:
            self.last_lb.configure(text=_t('%s（按了 %d 次）') % (it.label, it.count))
            if it.intervals:
                self.int_lb.configure(text=_t('同一顆鍵最近幾次的間隔：%s 毫秒；最短 %d 毫秒%s') % (
                    _t('、').join(str(x) for x in list(it.intervals)[-8:]), it.min_interval,
                    _t('\n⚠ 疑似連擊 %d 次') % it.chatter if it.chatter else ''), fg=T.BAD if it.chatter else T.MUTED)
            else:
                self.int_lb.configure(text=_t('連續按同一顆鍵，可以看兩次按下的間隔'), fg=T.MUTED)
        else:
            self.last_lb.configure(text=_t('還沒按任何鍵。直接按鍵盤上的鍵就會開始。'))
            self.int_lb.configure(text='', fg=T.MUTED)
        todo = t.untested()
        if todo:
            names = [x.label for x in todo]
            show = 8 if LANG == 'en' else 24        # 英文名稱比較長
            more = _t('…等 %d 項') % len(names) if len(names) > show else ''
            self.todo_lb.configure(text=_t('、').join(names[:show]) + more)
        else:
            self.todo_lb.configure(text=_t('全部都測到了 ✓') if total else '')
        bad = t.untestable()
        other = []
        if bad:
            other.append(_t('不能在這裡測：%s（滑鼠停在灰色的鍵上看原因）') % _t('、').join(x.label for x in bad[:8]) +
                         ('…' if len(bad) > 8 else ''))
        if t.unknown:
            other.append(_t('收到但對應不到這一層任何鍵：%s。如果你用官方驅動改過鍵又沒匯入，對應就會不準。')
                         % _t('、').join('%s×%d' % kv for kv in list(t.unknown.items())[-6:]))
        self.other_lb.configure(text='\n'.join(other))
        self.kb.redraw()

    def _update_live(self):
        """顯示「鍵盤目前在哪一層」（有連線時鍵盤會回報），和選的不同時提醒可以切換。"""
        lm = self.app.live_mode
        if lm is None or lm == self.layer.get():
            txt = ''
        else:
            txt = _t('鍵盤目前在「%s」→ 點這裡改用這一層') % S.LAYER_TITLES.get(lm, lm)
        if self.live_lb.cget('text') != txt:
            self.live_lb.configure(text=txt, fg=T.WARN)

    def _use_live(self):
        if self.app.live_mode is not None:
            self.layer.set(self.app.live_mode)
            self._layer_changed()

    # ------------------------------------------------------------ 選項
    def _layer_changed(self):
        self._save()
        self.rebuild()

    def _block_changed(self):
        if self.hook is not None:
            self.hook.block = bool(self.block.get())
        self._save()

    def _thr_changed(self):
        try:
            v = int(self.thr.get())
        except ValueError:
            return
        if self.tester is not None:
            self.tester.threshold = v
        self._save()

    def _save(self):
        st = self.app.store.settings
        st['tester_layer'] = int(self.layer.get())
        st['tester_sound'] = bool(self.sound.get())
        st['tester_block'] = bool(self.block.get())
        try:
            st['tester_threshold'] = int(self.thr.get())
        except ValueError:
            pass
        self.app.store.save_settings()

    def _on_click(self, key, event):
        """點鍵盤圖：顯示那一格的詳細資訊（測試是按實體鍵，不是點畫面）。"""
        if key == SCREEN_BLOCK:
            self.app.toast(_t('螢幕那一塊不是按鍵，不用測。螢幕的功能在「螢幕」頁。'), 'info')
            return
        items = self.by_key.get(key)
        if items:
            self.last_lb.configure(text=key.zh)
            self.int_lb.configure(text='\n'.join(self._item_short(it) for it in items) +
                                  _t('\n（滑鼠停在鍵上可以看完整說明）'), fg=T.MUTED)

    def _item_short(self, it):
        """一個項目的一行摘要（點鍵盤圖時顯示）。"""
        if it.role == 'fn':
            return _t('Fn 鍵：%s') % (_t('已確認 %d 次') % it.count if it.count else _t('按住 Fn 再按別的鍵來測'))
        name = C.describe(it.value).name if it.value is not None else _t('未知')
        if not it.testable:
            return _t('%s：%s（不能在這裡測）') % (it.label, name)
        state = _t('按了 %d 次') % it.count if it.tested else _t('還沒測到')
        if it.chatter:
            state += _t('，疑似連擊 %d 次') % it.chatter
        return _t('%s：%s（%s）') % (it.label, name, state)


def _make_click():
    """產生一個很短的「喀」聲（20 毫秒、逐漸變小的雜訊），存成暫存的 wav 檔，回傳路徑。"""
    import math
    import random
    import struct
    import wave
    path = os.path.join(tempfile.gettempdir(), 'gk87pro_click.wav')
    rate = 22050
    n = int(rate * 0.02)
    rnd = random.Random(87)
    frames = bytearray()
    for i in range(n):
        env = math.exp(-i / (n / 5.0))
        v = (rnd.uniform(-1, 1) * 0.6 + math.sin(i * 2 * math.pi * 1800 / rate) * 0.4) * env
        frames += struct.pack('<h', int(v * 9000))
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return path
