"""各個頁面（螢幕頁在 screen_page.py，鍵盤測試頁在 keytest_page.py）。

每一頁都是一個 Page（ttk.Frame），app.show_page() 第一次打開時才建立。頁面可以有這些方法，主視窗會在對的時機呼叫：
  on_show()           切換到這一頁時（重新讀取設定、更新畫面）
  on_hide()           離開這一頁時（停止動畫、停止錄製）
  on_model_changed()  連線到不同型號、或硬體設定（旋鈕、螢幕）改變時

改設定的流程都一樣：profile = self.app.store.profile(型號, 層) → 用 store 的 set_value 等函式修改
→ self.app.store.save_profile(...) 存檔 → 使用者按「寫入鍵盤」時 app.write_layer() 才真的送進鍵盤。

頁面一覽：
  HomePage     首頁：連線資訊、各層狀態、切換層
  KeysPage     按鍵設定：鍵盤圖＋右邊的功能面板（picker.py）
  KnobsPage    旋鈕：硬體設定（裝在哪、螢幕有沒有裝）和每個旋鈕的四個功能
  MacrosPage   巨集：建立、錄製、編輯、匯入匯出官方 .cms
  LightsPage   燈光：每層燈效（實驗）、固定顏色（實驗）、按鍵觸發燈效、標準層的燈效清單
  ManualPage   功能說明（內容在 manual.py）
  BackupPage   備份與匯入
  DiagPage     診斷：USB 存取方式、列出裝置、只讀測試、記錄
"""
import copy
import json
import os
import subprocess
import sys
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, colorchooser

from .. import builder
from .. import catalog as C
from .. import cmf
from .. import hidio
from .. import lighting as L
from .. import macros as M
from .. import officialfx as OFX
from .. import manual as MAN
from .. import models
from .. import protocol as P
from .. import store as S
from . import theme as T
from .keyboard_canvas import KeyboardCanvas, SCREEN_BLOCK
from .picker import FunctionPicker, PickerDialog
from ..i18n import _t, LANG

# 三個可以改鍵的板載層（分頁按鈕用）
ONBOARD = [(P.MODE_LAYER1, _t('板載層 1（Win）')), (P.MODE_LAYER2, _t('板載層 2（Mac）')), (P.MODE_LAYER3, _t('板載層 3'))]


def open_folder(path):
    """用檔案總管打開資料夾（其他系統用對應的指令）。"""
    try:
        if sys.platform == 'win32':
            os.startfile(path)
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', path])
        else:
            subprocess.Popen(['xdg-open', path])
    except Exception as e:  # noqa
        messagebox.showinfo(_t('資料夾位置'), path)


class Page(ttk.Frame):
    """所有頁面的共同基礎：標題列、卡片、各層狀態文字。"""
    title = ''

    def __init__(self, master, app):
        ttk.Frame.__init__(self, master, style='Bg.TFrame')
        self.app = app

    def header(self, text, sub='', help_section=None):
        """頁面標題。help_section 是 manual.py 的段落標題，有給就在右邊放「這頁的說明」按鈕。"""
        h = ttk.Frame(self, style='Bg.TFrame')
        h.pack(fill='x', pady=(4, 6))
        ttk.Label(h, text=text, style='BigTitle.TLabel').pack(side='left')
        if help_section:
            ttk.Button(h, text=_t('這頁的說明'), command=lambda: self.app.show_help(help_section)).pack(side='right')
        if sub:
            ttk.Label(h, text=sub, style='BgMuted.TLabel').pack(side='left', padx=14, pady=(6, 0))
        return h

    def card(self, parent=None, **pack):
        """一塊卡片（深色底的框）。"""
        c = ttk.Frame(parent or self, style='Card.TFrame', padding=14)
        c.pack(**(pack or {'fill': 'x', 'pady': 5}))
        return c

    def state_text(self, mode):
        """某一層「鍵盤裡是不是最新的」的文字和顏色（見 store.written_state）。"""
        prof = self.app.store.profile(self.app.model, mode)
        st, when = self.app.store.written_state(self.app.model, mode, prof)
        if st == 'same':
            return _t('✓ 鍵盤裡是最新的（%s 寫入）') % when, T.OK
        if st == 'changed':
            return _t('● 有修改還沒寫入（上次寫入 %s）') % when, T.WARN
        if st == 'incomplete':
            return _t('✕ 上次沒有寫完，請再寫入一次'), T.BAD
        return _t('○ 還沒用本程式寫入過'), T.MUTED


# =================================================================== 首頁
class HomePage(Page):
    """首頁：鍵盤資訊、各層寫入狀態、讓鍵盤切換到某一層、使用步驟。"""

    def __init__(self, master, app):
        Page.__init__(self, master, app)
        self.header(_t('首頁'), _t('小呆蟲 SKYLOONG GK87 Pro 專用'), help_section=_t('快速上手'))
        sf = T.ScrollFrame(self, bg=T.BG, inner_style='Bg.TFrame', style='Bg.TFrame')
        sf.pack(fill='both', expand=True)
        body = sf.inner
        row = ttk.Frame(body, style='Bg.TFrame')
        row.pack(fill='x')
        self.c1 = ttk.Frame(row, style='Card.TFrame', padding=14)
        self.c1.pack(side='left', fill='both', expand=True, padx=(0, 6), pady=5)
        self.c2 = ttk.Frame(row, style='Card.TFrame', padding=14)
        self.c2.pack(side='left', fill='both', expand=True, padx=(6, 0), pady=5)
        ttk.Label(self.c1, text=_t('鍵盤'), style='Section.TLabel').pack(anchor='w')
        self.info = ttk.Label(self.c1, text='', justify='left')
        self.info.pack(anchor='w', pady=6)
        br = ttk.Frame(self.c1)
        br.pack(anchor='w', pady=(4, 0))
        ttk.Button(br, text=_t('連線'), style='Accent.TButton', command=lambda: app.connect()).pack(side='left')
        ttk.Button(br, text=_t('用模擬鍵盤試用'), command=lambda: app.connect(sim=True)).pack(side='left', padx=6)
        self.auto = tk.IntVar(value=1 if app.auto_connect_on() else 0)
        ttk.Checkbutton(self.c1, text=_t('自動連線（開程式時、拔線再插回都會自己連上）'), variable=self.auto,
                        command=lambda: app.set_auto_connect(self.auto.get())).pack(anchor='w', pady=(8, 0))
        ttk.Label(self.c1, text=_t('讓鍵盤切換到：'), style='Muted.TLabel').pack(anchor='w', pady=(12, 2))
        sr = ttk.Frame(self.c1)
        sr.pack(anchor='w')
        for mode, name in [(P.MODE_STANDARD, _t('標準層'))] + ONBOARD:
            ttk.Button(sr, text=name, command=lambda m=mode: app.switch_layer(m)).pack(side='left', padx=(0, 4))

        ttk.Label(self.c2, text=_t('各層狀態'), style='Section.TLabel').pack(anchor='w')
        self.layer_rows = ttk.Frame(self.c2)
        self.layer_rows.pack(fill='x', pady=6)

        c3 = self.card(body)
        ttk.Label(c3, text=_t('使用步驟'), style='Section.TLabel').pack(anchor='w')
        steps = (_t('1. USB 線直接接電腦，撥動開關撥到有線（USB）。無線、藍牙模式不能設定。\n'
                 '2. 先關掉官方驅動 GK6+（右下角系統匣圖示 → 右鍵 → 退出）。\n'
                 '3. 鍵盤接上後會自動連線；沒連上就按右上角「連線」。沒有鍵盤也可以按「模擬鍵盤」先試用。第一次建議到「診斷」頁按「只讀測試」。\n'
                 '4. 到「旋鈕」頁勾選你實際裝旋鈕的位置、螢幕有沒有裝，鍵盤圖就會照實際樣子畫。\n'
                 '5. 到「按鍵設定」「旋鈕」「燈光」修改，按「寫入鍵盤」。每一層要分別寫入。\n'
                 '6. 用 Fn+6（Win 層）、Fn+7（Mac 層）切換；標準層不會套用你的按鍵設定。\n'
                 '7. 螢幕：調亮度、時間、主題用鍵盤就能做；換圖片要把螢幕拔下來接線，詳見「螢幕」頁。'))
        T.wrap_label(c3, steps, style='TLabel', width=110).pack(anchor='w', pady=4, fill='x')
        c4 = self.card(body)
        ttk.Label(c4, text=_t('先知道這幾件事'), style='Section.TLabel').pack(anchor='w')
        notes = (_t('• 鍵盤沒辦法把設定讀回電腦（官方驅動也一樣），本程式以「存在電腦裡的設定」為準。'
                 '第一次寫入前，畫面上是官方驅動的預設值。\n'
                 '• 寫入格式和官方驅動逐位元組相同（比對過 263 組設定，全部一致），也只會送官方會送的指令，不會刷韌體。\n'
                 '• 每次寫入前都會自動備份；改壞了可以到「備份與匯入」還原。\n'
                 '• 螢幕：亮度、時間、主題用鍵盤就能調（Fn + 選單鍵 長按 3 秒進螢幕選單）；換圖片、月曆要把螢幕拔下來接線，'
                 '在「螢幕」頁操作。\n'
                 '• 所有說明都在「功能說明」頁（可以搜尋）；每頁右上角「這頁的說明」會直接跳到相關段落。'))
        T.wrap_label(c4, notes, style='TLabel', width=110).pack(anchor='w', pady=4, fill='x')

    def on_show(self):
        a = self.app
        if a.session is None:
            txt = (_t('尚未連線。\n目前編輯的型號：%s\n（沒連線也能先改設定，之後再連線寫入）') % a.model.name)
        else:
            d = a.dev_info
            txt = (_t('%s\n型號編號：%s\n韌體：%s（FWID 0x%08X）\n按鍵矩陣：%d × %d\n序號：%012X\n連線方式：%s')
                   % (_t('模擬鍵盤（沒有真的連到硬體）') if a.sim else _t('已連線'), d['ModelID'],
                      P.version_text(d['FWVersion']), d['FWID'], d['cols'], d['rows'], d['DeviceID'], _t(a.backend_name)))
            if a.live_mode:
                txt += _t('\n鍵盤目前所在：%s') % S.LAYER_TITLES.get(a.live_mode, a.live_mode)
        hw = a.hw()
        txt += '\n' + models.hardware_text(hw['knobs'], hw['screen'])
        self.info.configure(text=txt)
        for w in self.layer_rows.winfo_children():
            w.destroy()
        for mode, name in ONBOARD + [(P.MODE_STANDARD, _t('標準層（燈效）'))]:
            r = ttk.Frame(self.layer_rows)
            r.pack(fill='x', pady=3)
            ttk.Label(r, text=name, width=16).pack(side='left')
            t, col = self.state_text(mode)
            tk.Label(r, text=t, bg=T.PANEL, fg=col, font=T.font(10)).pack(side='left')
            ttk.Button(r, text=_t('寫入'), command=lambda m=mode: self.app.write_layer(m)).pack(side='right')


# =================================================================== 按鍵設定
class KeysPage(Page):
    """按鍵設定：上方選層和「一般／按住 Fn 時」，左邊鍵盤圖，右邊目前選的鍵和功能面板。
    self.mode＝正在編輯哪一層，self.fn＝1 代表編輯「按住 Fn 時」，self.sel＝選到的鍵。"""

    def __init__(self, master, app):
        Page.__init__(self, master, app)
        self.mode = tk.IntVar(value=P.MODE_LAYER1)
        self.fn = tk.IntVar(value=0)
        self.sel = None
        h = self.header(_t('按鍵設定'), _t('點鍵盤上的鍵 → 在右邊選新功能 → 按「寫入鍵盤」'), help_section=_t('按鍵設定'))
        bar = ttk.Frame(self, style='Card.TFrame', padding=(10, 8))
        bar.pack(fill='x')
        self.seg_layer = T.segmented(bar, ONBOARD, self.mode, lambda v: self.reload())
        self.seg_layer.pack(side='left')
        ttk.Label(bar, text=_t('　')).pack(side='left')
        self.seg_fn = T.segmented(bar, [(0, _t('一般')), (1, _t('按住 Fn 時'))], self.fn, lambda v: self.reload())
        self.seg_fn.pack(side='left', padx=8)
        ttk.Button(bar, text=_t('寫入鍵盤'), style='Accent.TButton',
                   command=lambda: self.app.write_layer(self.mode.get())).pack(side='right')
        ttk.Button(bar, text=_t('恢復官方預設'), command=self.reset_layer).pack(side='right', padx=6)
        self.state_lb = tk.Label(bar, text='', bg=T.PANEL, fg=T.MUTED, font=T.font(10))
        self.state_lb.pack(side='right', padx=10)

        body = ttk.Frame(self, style='Bg.TFrame')
        body.pack(fill='both', expand=True, pady=(6, 0))
        # 右邊的設定欄先放，視窗變窄時縮的是鍵盤圖，不是設定欄
        right = ttk.Frame(body, style='Card.TFrame', padding=T.px(10), width=T.px(410))
        right.pack(side='right', fill='y', padx=(T.px(8), 0))
        right.pack_propagate(False)
        left = ttk.Frame(body, style='Card.TFrame', padding=T.px(6))
        left.pack(side='left', fill='both', expand=True)
        leg = ttk.Frame(left)
        leg.pack(side='bottom', fill='x', pady=(4, 0))
        for col, txt in ((T.ACCENT, _t('金框＝和官方預設不同')), (T.CATEGORY_COLORS['media'], _t('多媒體')),
                         (T.CATEGORY_COLORS['combo'], _t('組合鍵')), (T.CATEGORY_COLORS['macro'], _t('巨集')),
                         (T.CATEGORY_COLORS['light'], _t('背光／切層')), (T.CATEGORY_COLORS['disable'], _t('停用')),
                         ('#3a3f4f', _t('固定（不能改）'))):
            tk.Label(leg, text='■', fg=col, bg=T.PANEL, font=T.font(12)).pack(side='left')
            tk.Label(leg, text=txt, fg=T.MUTED, bg=T.PANEL, font=T.font(9)).pack(side='left', padx=(0, 10))
        T.wrap_label(left, _t('旋鈕位置（金色圓圈）點一下會列出它的「按下、左轉、右轉、裝一般按鍵時」四個設定。'
                           '鍵盤下方兩格是分離空白鍵的左段和右段。把滑鼠停在鍵上可以看說明。'), width=100).pack(
            side='bottom', anchor='w', fill='x')
        self.kb = KeyboardCanvas(left, app.model, width=T.px(640), on_click=self.on_key, info_fn=self.key_info,
                                 hw_fn=app.hw)
        self.kb.pack(fill='both', expand=True)

        self.k_title = ttk.Label(right, text=_t('請先點選一顆鍵'), style='Title.TLabel')
        self.k_title.pack(anchor='w')
        self.k_now = T.WrapTkLabel(right, text='', wrap_px=T.px(380), bg=T.PANEL, fg=T.ACCENT, font=T.font(11, True),
                                   anchor='w')
        self.k_now.pack(anchor='w', fill='x', pady=(4, 0))
        T.fit_width(self.k_now)
        self.k_desc = T.WrapTkLabel(right, text='', wrap_px=T.px(380), bg=T.PANEL, fg=T.MUTED, font=T.font(10),
                                    anchor='w')
        self.k_desc.pack(anchor='w', fill='x', pady=(2, 4))
        T.fit_width(self.k_desc)
        self.k_btns = ttk.Frame(right)
        self.k_btns.pack(fill='x')
        ttk.Button(self.k_btns, text=_t('恢復這顆鍵的預設'), command=self.reset_key).pack(side='left')
        ttk.Button(self.k_btns, text=_t('恢復成原本的鍵'), command=self.plain_key).pack(side='left', padx=6)
        self.picker = FunctionPicker(right, app, self.apply)
        self.picker.pack(fill='both', expand=True, pady=(6, 0))
        self.reload()

    def on_model_changed(self):
        self.kb.model = self.app.model
        self.sel = None
        self.reload()

    def on_show(self):
        self.reload()

    @property
    def is_mac(self):
        """Mac 層（板載層 2）的快捷鍵要顯示成 Cmd、Opt。"""
        return self.mode.get() == P.MODE_LAYER2

    def profile(self):
        """目前正在編輯的那一層設定。"""
        return self.app.store.profile(self.app.model, self.mode.get())

    def default_value(self, key, fn):
        """這顆鍵的官方預設功能（用來判斷要不要畫金框）。預設設定會快取，換層才重讀。"""
        if not hasattr(self, '_defaults') or self._defaults[0] != (self.app.model.id, self.mode.get()):
            self._defaults = ((self.app.model.id, self.mode.get()), self.app.model.default_profile(self.mode.get()))
        return S.get_value(self._defaults[1], key.logic, fn)

    def target_key(self, key):
        """畫面上的旋鈕格子 → 實際要設定的按鍵。（目前兩種情況都直接回傳原本的鍵，保留給以後調整。）"""
        if key.knob_of is not None and key.knob_role == 'key' and self.fn.get() == 0:
            return key
        return key

    def key_info(self, key):
        """告訴鍵盤圖每顆鍵要顯示什麼（格式見 keyboard_canvas.py 開頭）。"""
        fn = bool(self.fn.get())
        prof = self.app.store.view(self.app.model, self.mode.get())     # 只看不改
        if key.knob_of is not None and self.kb.knob_installed(key):
            kn = key.knob_of
            parts = []
            for role, k in kn.parts():
                v = S.get_value(prof, k.logic, fn)
                if v is not None:
                    parts.append(_t('%s：%s') % (models.KNOB_ROLE_TEXT[role], C.describe(v, self.is_mac).name))
            changed = any(S.get_value(prof, k.logic, fn) != self.default_value(k, fn) for _, k in kn.parts())
            known = self.app.hw().get('knobs') is not None
            return {'label': key.label, 'main': _t('旋鈕 ').strip(), 'changed': changed,
                    'tooltip': _t('%s 位置（%s）\n%s\n\n點一下編輯（旋轉功能也可以到「旋鈕」頁一次設定）')
                               % (key.label, _t('裝著旋鈕') if known else _t('可裝旋鈕'), '\n'.join(parts))}
        if key.name == 'Fn':
            return {'main': 'Fn', 'fill': '#3a3f4f', 'locked': True, 'tooltip': _t('Fn 鍵本身不能改（官方限制）')}
        if fn:
            res = self.app.model.fn_reserved(key)
            if res:
                return {'main': _t('固定'), 'fill': '#3a3f4f', 'locked': True, 'text': T.MUTED,
                        'tooltip': _t('Fn + %s：%s\n（韌體固定，不能改）') % (key.label, res)}
        v = S.get_value(prof, key.logic, fn)
        f = C.describe(v, self.is_mac)
        dv = self.default_value(key, fn)
        main = f.short
        if v == C.MACRO:
            mi = S.get_macro(prof, key.logic, fn) or {}
            m = self.app.store.macros().get(mi.get('GUID'))
            main = m['Name'] if m else _t('巨集遺失')
        natural = PLAIN_KEYS.get(key.name)
        show = main if (main != key.label and v != natural) else ''
        info = {'main': show, 'changed': v != dv,
                'fill': T.CATEGORY_COLORS.get(f.category) if v != natural else None}
        tip = _t('%s%s\n目前：%s\n%s') % ('Fn + ' if fn else '', key.zh, f.name, f.desc)
        if dv is not None and v != dv:
            tip += _t('\n官方預設：%s') % C.describe(dv, self.is_mac).name
        if fn and self.app.model.fn_firmware_first(key):
            tip += _t('\n注意：說明書寫 Fn+%s 是「%s」，韌體可能會優先處理') % (key.label, self.app.model.fn_firmware_first(key))
        if key.name in ('Left Space', 'Space', 'Right Space'):
            tip += _t('\n（空白鍵可以設定「短按／長按」）')
        info['tooltip'] = tip
        return info

    def reload(self):
        """重新整理整頁（換層、換一般／Fn、設定改變後）。"""
        self.seg_layer.refresh()
        self.seg_fn.refresh()
        t, col = self.state_text(self.mode.get())
        self.state_lb.configure(text=t, fg=col)
        self.kb.redraw()
        self.show_selected()

    def on_key(self, key, event=None):
        """點了鍵盤圖上的一顆鍵：一般鍵直接選取；裝著旋鈕的位置跳出四個功能的選單；螢幕那一塊跳出螢幕選單。"""
        fn = bool(self.fn.get())
        if key == SCREEN_BLOCK:
            self._screen_menu(event)
            return
        if key.knob_of is not None and not self.kb.knob_installed(key):
            # 這個位置沒裝旋鈕：直接編輯「裝一般按鍵時」的功能
            self.select(key.knob_of.key or key)
            return
        if key.name == 'Fn' or (fn and self.app.model.fn_reserved(key)):
            self.sel = None
            self.k_title.configure(text='Fn + %s' % key.label if fn else _t('Fn 鍵'))
            self.k_now.configure(text=T.nb(self.app.model.fn_reserved(key) or _t('Fn 鍵本身不能改')))
            self.k_desc.configure(text=T.nb(_t('這是韌體固定的功能，不能改。完整清單在「功能說明」→「Fn 組合鍵大全」。')))
            self.kb.set_selected([key])
            return
        if key.knob_of is not None:
            kn = key.knob_of
            menu = tk.Menu(self, tearoff=0, bg=T.PANEL2, fg=T.TEXT, activebackground=T.ACCENT,
                           activeforeground='#111', font=T.font(10))
            for role, k in kn.parts():
                v = S.get_value(self.profile(), k.logic, fn)
                menu.add_command(label=_t('%s：%s') % (models.KNOB_ROLE_TEXT[role], C.describe(v, self.is_mac).name),
                                 command=lambda k=k: self.select(k))
            x = event.x_root if event is not None else self.winfo_pointerx()
            y = event.y_root if event is not None else self.winfo_pointery()
            menu.tk_popup(x, y)
            return
        self.select(key)

    def _screen_menu(self, event):
        """點了鍵盤圖上「螢幕」那一塊時的選單。"""
        fn = bool(self.fn.get())
        menu = tk.Menu(self, tearoff=0, bg=T.PANEL2, fg=T.TEXT, activebackground=T.ACCENT,
                       activeforeground='#111', font=T.font(10))
        menu.add_command(label=_t('這裡裝的是螢幕 → 前往「螢幕」頁'), command=lambda: self.app.show_page('screen'))
        menu.add_separator()
        menu.add_command(label=_t('拆掉螢幕後，這 6 顆鍵的功能：'), state='disabled')
        for name in models.SCREEN_KEYS:
            k = next((x for x in self.app.model.keys if x.name == name), None)
            if k is None:
                continue
            v = S.get_value(self.profile(), k.logic, fn)
            menu.add_command(label=_t('    %s：%s') % (k.label, C.describe(v, self.is_mac).name),
                             command=lambda k=k: self.select(k))
        menu.add_separator()
        menu.add_command(label=_t('我沒有裝螢幕（改成畫 6 顆鍵）'), command=lambda: self.app.set_hw(screen=False))
        x = event.x_root if event is not None else self.winfo_pointerx()
        y = event.y_root if event is not None else self.winfo_pointery()
        menu.tk_popup(x, y)

    def select(self, key):
        """選取一顆鍵並在右邊顯示它的設定。"""
        self.sel = key
        self.kb.set_selected([key])
        self.show_selected()

    def show_selected(self):
        """更新右邊「目前選的鍵」的標題、目前功能、官方預設，並把設定帶進功能面板。"""
        key = self.sel
        fn = bool(self.fn.get())
        if key is None:
            return
        prof = self.profile()
        v = S.get_value(prof, key.logic, fn)
        f = C.describe(v, self.is_mac)
        if key.knob_of is not None and self.kb.knob_installed(key):
            name = _t('%s 旋鈕：%s') % (key.knob_of.label, models.KNOB_ROLE_TEXT[key.knob_role])
        elif key.knob_of is not None:
            name = ('Fn + ' if fn else '') + key.knob_of.label + _t(' 鍵（沒裝旋鈕）')
        elif key.name in models.SCREEN_KEYS and self.app.hw().get('screen'):
            name = ('Fn + ' if fn else '') + key.zh + _t('（拆掉螢幕後才有）')
        else:
            name = ('Fn + ' if fn else '') + key.zh
        self.k_title.configure(text=name)
        now = _t('目前：') + f.name
        if v == C.MACRO:
            mi = S.get_macro(prof, key.logic, fn) or {}
            m = self.app.store.macros().get(mi.get('GUID'))
            now = _t('目前：巨集「%s」，%s') % (m['Name'] if m else _t('找不到這個巨集'), M.STOP_MODE_TEXT.get(
                int(mi.get('StopMode') or 1), '') + (_t('（%s 次）') % mi.get('Repeats') if int(mi.get('StopMode') or 1) == 1 else ''))
        self.k_now.configure(text=T.nb(now))
        dv = self.default_value(key, fn)
        extra = f.desc
        if dv is not None:
            extra += _t('\n官方預設：') + C.describe(dv, self.is_mac).name
        if fn and self.app.model.fn_firmware_first(key):
            extra += _t('\n注意：說明書寫 Fn+%s 是「%s」，韌體可能會優先處理。') % (key.label, self.app.model.fn_firmware_first(key))
        self.k_desc.configure(text=T.nb(extra))
        self.picker.configure_for(fn, self.is_mac, key.name in ('Left Space', 'Space', 'Right Space'))
        self.picker.load_current(v, S.get_macro(prof, key.logic, fn) if v == C.MACRO else None)

    def apply(self, value, macro):
        """功能面板按了「套用」：把功能存進目前這一層（還沒寫進鍵盤）。"""
        key = self.sel
        if key is None:
            self.app.toast(_t('請先在鍵盤上點一顆鍵'), 'warn')
            return
        fn = bool(self.fn.get())
        if value == C.MACRO and fn:
            self.app.toast(_t('Fn 層不能放巨集'), 'bad')
            return
        prof = self.profile()
        if S.find_entry(prof, key.logic, fn) is None and fn:
            # Fn 層沒有這顆鍵的條目（官方預設也沒有），新增一個
            pass
        S.set_value(prof, key.logic, value, fn, macro)
        self.app.store.save_profile(self.app.model, self.mode.get(), prof)
        self.app.toast(_t('已設定：%s → %s（記得按「寫入鍵盤」）') % (key.zh, C.describe(value, self.is_mac).name), 'ok')
        self.reload()

    def reset_key(self):
        """這顆鍵恢復官方預設（保留它的按鍵觸發燈效）。"""
        key = self.sel
        if key is None:
            return
        fn = bool(self.fn.get())
        prof = self.profile()
        dp = self.app.model.default_profile(self.mode.get())
        de = S.find_entry(dp, key.logic, fn)
        e = S.find_entry(prof, key.logic, fn)
        if de is None:
            if e is not None:
                lst = prof['FnKeySet' if fn else 'KeySet']
                lst.remove(e)
        elif e is None:
            prof['FnKeySet' if fn else 'KeySet'].append(copy.deepcopy(de))
        else:
            keep_le = e.get('KeyLE')
            e.clear()
            e.update(copy.deepcopy(de))
            if keep_le is not None and not fn:
                e['KeyLE'] = keep_le
        self.app.store.save_profile(self.app.model, self.mode.get(), prof)
        self.reload()

    def plain_key(self):
        """讓這顆鍵送出它本來的按鍵（例如 F7 就是 F7）。"""
        key = self.sel
        if key is None:
            return
        plain = PLAIN_KEYS.get(key.name)
        if plain is None:
            self.app.toast(_t('這顆鍵沒有「原本的按鍵」可以恢復（旋鈕的旋轉沒有實體按鍵），請直接選功能'), 'warn')
            return
        self.apply(plain, None)

    def reset_layer(self):
        """整層恢復官方預設（會先備份）。"""
        name = dict(ONBOARD)[self.mode.get()]
        if not messagebox.askyesno(_t('恢復官方預設'), _t('把「%s」的按鍵、Fn 層、旋鈕、燈效全部恢復成官方驅動的預設值？\n'
                                                '（只改電腦裡的設定，要再按「寫入鍵盤」才會寫進鍵盤）') % name):
            return
        self.app.store.backup(self.app.model, self.mode.get(), self.profile(), '恢復預設前')
        self.app.store.reset_profile(self.app.model, self.mode.get())
        self.reload()
        self.app.toast(_t('已恢復官方預設（尚未寫入鍵盤）'), 'ok')


# 每顆實體鍵「本來的功能」（「恢復成原本的鍵」用）：keymap 的 KeyName → 功能數值（表在 models.py）
PLAIN_KEYS = models.plain_key_values()


# =================================================================== 旋鈕
# 旋鈕頁的「快速套用常用組合」：(說明, 左轉, 右轉, 按下)。數值格式見 catalog.py 開頭，想加組合就加一行
KNOB_PRESETS = [
    (_t('音量：左轉小聲、右轉大聲、按下靜音'), 0x030000EA, 0x030000E9, 0x030000E2),
    (_t('畫面縮放：左轉縮小、右轉放大、按下恢復 100%'), 0x02002D01, 0x02002E01, 0x02002701),
    (_t('切歌：左轉上一首、右轉下一首、按下播放／暫停'), 0x030000B6, 0x030000B5, 0x030000CD),
    (_t('瀏覽器分頁：左轉上一個、右轉下一個、按下新分頁'), 0x02002B03, 0x02002B01, 0x02001701),
    (_t('虛擬桌面：左右切換、按下工作檢視（Windows）'), 0x02005009, 0x02004F09, 0x02002B08),
    (_t('放大鏡：左轉縮小、右轉放大、按下關閉放大鏡（Windows）'), 0x02002D08, 0x02002E08, 0x02002908),
    (_t('背光亮度：左轉變暗、右轉變亮、按下開關背光'), 0x09020002, 0x09020001, 0x09060002),
    (_t('燈效速度：左轉變慢、右轉變快、按下暫停燈效'), 0x09030002, 0x09030001, 0x09060001),
    (_t('捲動頁面：左轉 Page Up、右轉 Page Down、按下 Home'), 0x02004B00, 0x02004E00, 0x02004A00),
    (_t('上下移動：左轉 ↑、右轉 ↓、按下 Enter'), 0x02005200, 0x02005100, 0x02002800),
    (_t('左右移動：左轉 ←、右轉 →、按下 Enter'), 0x02005000, 0x02004F00, 0x02002800),
    (_t('復原／重做：左轉復原、右轉重做、按下存檔'), 0x02001D01, 0x02001C01, 0x02001601),
    (_t('Mac 縮放：左轉 Cmd+-、右轉 Cmd+=、按下 Cmd+0'), 0x02002D08, 0x02002E08, 0x02002708),
]


class KnobsPage(Page):
    """旋鈕頁：上方硬體設定（哪幾個位置裝了旋鈕、螢幕有沒有裝，存在 settings.json），
    下方每個旋鈕位置一張卡片：裝著旋鈕的列出四個功能，沒裝的只列「裝一般按鍵時」。"""

    def __init__(self, master, app):
        Page.__init__(self, master, app)
        self.mode = tk.IntVar(value=P.MODE_LAYER1)
        self.header(_t('旋鈕'), _t('GK87 Pro 有 6 個位置能裝旋鈕，每個都有「左轉、右轉、按下」'), help_section=_t('旋鈕與螢幕的位置'))
        bar = ttk.Frame(self, style='Card.TFrame', padding=(10, 8))
        bar.pack(fill='x')
        self.seg = T.segmented(bar, ONBOARD, self.mode, lambda v: self.reload())
        self.seg.pack(side='left')
        ttk.Button(bar, text=_t('寫入鍵盤'), style='Accent.TButton',
                   command=lambda: self.app.write_layer(self.mode.get())).pack(side='right')
        self.state_lb = tk.Label(bar, text='', bg=T.PANEL, fg=T.MUTED, font=T.font(10))
        self.state_lb.pack(side='right', padx=10)

        hwc = ttk.Frame(self, style='Card.TFrame', padding=(T.px(12), T.px(8)))
        hwc.pack(fill='x', pady=(6, 0))
        ttk.Label(hwc, text=_t('你的旋鈕裝在哪裡？（勾選實際裝旋鈕的位置，鍵盤圖和這頁會照實際樣子顯示）'),
                  style='Section.TLabel').pack(anchor='w')
        row = ttk.Frame(hwc)
        row.pack(anchor='w', pady=(4, 0))
        self.kvars = {}
        for base in models.KNOB_BASES:
            v = tk.IntVar(value=0)
            self.kvars[base] = v
            ttk.Checkbutton(row, text=models.KEY_LABELS.get(base, base), variable=v,
                            command=self.save_hw).pack(side='left', padx=(0, T.px(10)))
        self.svar = tk.IntVar(value=1)
        ttk.Checkbutton(row, text=_t('螢幕有裝（在 Ins～PgDn 那一塊）'), variable=self.svar,
                        command=self.save_hw).pack(side='left', padx=(T.px(16), 0))
        ttk.Button(row, text=_t('6 個都顯示'), command=lambda: self.app.set_hw(knobs=None)).pack(side='left',
                                                                                           padx=(T.px(16), 0))
        self.hw_lb = T.wrap_label(hwc, '', width=140)
        self.hw_lb.pack(anchor='w', fill='x', pady=(4, 0))

        sf = T.ScrollFrame(self, bg=T.BG, inner_style='Bg.TFrame', style='Bg.TFrame')
        sf.pack(fill='both', expand=True, pady=(6, 0))
        self.grid = sf.inner
        self.reload()

    @property
    def is_mac(self):
        """Mac 層（板載層 2）的快捷鍵要顯示成 Cmd、Opt。"""
        return self.mode.get() == P.MODE_LAYER2

    def on_show(self):
        self.reload()

    def on_model_changed(self):
        self.reload()

    def save_hw(self):
        """硬體設定的勾選框改變時：存起來並重畫所有頁面。"""
        knobs = set(b for b, v in self.kvars.items() if v.get())
        self.app.set_hw(knobs=knobs, screen=bool(self.svar.get()))

    def reload(self):
        """重建所有旋鈕卡片。"""
        self.seg.refresh()
        t, col = self.state_text(self.mode.get())
        self.state_lb.configure(text=t, fg=col)
        hw = self.app.hw()
        knobs = hw['knobs']
        for b, v in self.kvars.items():
            v.set(1 if knobs is not None and b in knobs else 0)
        self.svar.set(1 if hw['screen'] else 0)
        if knobs is None:
            self.hw_lb.configure(text=T.nb(_t('還沒設定：下面 6 個位置都先當作「可以裝旋鈕」顯示。勾選你實際裝旋鈕的位置後，'
                                           '沒裝的位置會變成一般按鍵（只剩「裝一般按鍵時」的設定）。'
                                           '拆掉螢幕不會多出旋鈕位置：螢幕那一格放回的是 6 顆一般按鍵。')),
                                 foreground=T.WARN)
        else:
            self.hw_lb.configure(text=T.nb(models.hardware_text(knobs, hw['screen']) +
                                           _t('。沒勾的位置當一般按鍵用；旋鈕拔掉換成一般軸體和鍵帽也可以。')),
                                 foreground=T.MUTED)
        for w in self.grid.winfo_children():
            w.destroy()
        prof = self.app.store.profile(self.app.model, self.mode.get())
        order = list(self.app.model.knobs)
        if knobs is not None:
            order.sort(key=lambda kn: 0 if kn.base in knobs else 1)
        for i, kn in enumerate(order):
            installed = knobs is None or kn.base in knobs
            card = ttk.Frame(self.grid, style='Card.TFrame', padding=12)
            card.grid(row=i // 3, column=i % 3, sticky='nsew', padx=4, pady=4)
            self.grid.columnconfigure(i % 3, weight=1)
            top = ttk.Frame(card)
            top.pack(fill='x')
            d = T.px(46)
            cv = tk.Canvas(top, width=d, height=d, bg=T.PANEL, highlightthickness=0)
            cv.pack(side='left')
            if installed:
                cv.create_oval(T.px(4), T.px(4), d - T.px(4), d - T.px(4), outline=T.ACCENT, width=2)
            else:
                cv.create_rectangle(T.px(6), T.px(6), d - T.px(6), d - T.px(6), outline=T.MUTED, width=1)
            cv.create_text(d / 2, d / 2, text=kn.label, fill=T.TEXT, font=T.font(8, True))
            tt = ttk.Frame(top)
            tt.pack(side='left', padx=8, fill='x', expand=True)
            ttk.Label(tt, text=_t('%s 位置') % kn.label, style='Title.TLabel').pack(anchor='w')
            status = (_t('裝著旋鈕') if knobs is not None else _t('可以裝旋鈕')) if installed else _t('沒裝旋鈕（目前是一般按鍵）')
            tk.Label(tt, text=status, bg=T.PANEL, fg=T.ACCENT if installed else T.MUTED,
                     font=T.font(9)).pack(anchor='w')
            roles = ('left', 'right', 'press', 'key') if installed else ('key',)
            for role in roles:
                k = getattr(kn, role)
                if k is None:
                    continue
                r = ttk.Frame(card)
                r.pack(fill='x', pady=2)
                ttk.Label(r, text=models.KNOB_ROLE_TEXT[role], width=12, style='Muted.TLabel').pack(side='left')
                v = S.get_value(prof, k.logic)
                f = C.describe(v, self.is_mac)
                text = f.name
                if v == C.MACRO:
                    mi = S.get_macro(prof, k.logic) or {}
                    mm = self.app.store.macros().get(mi.get('GUID'))
                    text = _t('巨集：') + (mm['Name'] if mm else _t('（遺失）'))
                lb = T.WrapLabel(r, text=text, style='TLabel', width=22)
                lb.pack(side='left', fill='x', expand=True)
                T.Tooltip(lb, f.desc)
                ttk.Button(r, text=_t('變更'), command=lambda k=k, role=role, kn=kn: self.change(kn, k, role)).pack(
                    side='right')
            if installed:
                pr = ttk.Frame(card)
                pr.pack(fill='x', pady=(8, 0))
                cb = ttk.Combobox(pr, state='readonly', values=[p[0] for p in KNOB_PRESETS], height=14)
                cb.set(_t('快速套用常用組合…'))
                cb.pack(side='left', fill='x', expand=True)
                cb.bind('<<ComboboxSelected>>', lambda e, kn=kn, cb=cb: self.preset(kn, cb.current()))
            else:
                T.wrap_label(card, _t('裝上旋鈕後，在上面勾選這個位置，就會出現左轉、右轉、按下的設定。'),
                             width=40).pack(anchor='w', fill='x', pady=(6, 0))

    def change(self, kn, key, role):
        """按了某一列的「變更」：跳出功能選擇視窗（picker.PickerDialog）。"""
        def done(value, macro):
            prof = self.app.store.profile(self.app.model, self.mode.get())
            S.set_value(prof, key.logic, value, False, macro)
            self.app.store.save_profile(self.app.model, self.mode.get(), prof)
            self.app.toast(_t('%s %s → %s（記得寫入鍵盤）') % (kn.label, models.KNOB_ROLE_TEXT[role],
                                                    C.describe(value, self.is_mac).name), 'ok')
            self.reload()

        prof = self.app.store.profile(self.app.model, self.mode.get())
        v = S.get_value(prof, key.logic)
        PickerDialog(self.app, _t('%s 位置：%s') % (kn.label, models.KNOB_ROLE_TEXT[role]), done, False, self.is_mac,
                     False, current=(v, S.get_macro(prof, key.logic) if v == C.MACRO else None))

    def preset(self, kn, idx):
        """套用 KNOB_PRESETS 裡的第 idx 組（左轉、右轉、按下一次設好）。"""
        if idx < 0:
            return
        name, left, right, press = KNOB_PRESETS[idx]
        prof = self.app.store.profile(self.app.model, self.mode.get())
        for role, v in (('left', left), ('right', right), ('press', press)):
            k = getattr(kn, role)
            if k is not None:
                S.set_value(prof, k.logic, v)
        self.app.store.save_profile(self.app.model, self.mode.get(), prof)
        self.app.toast(_t('%s：%s（記得寫入鍵盤）') % (kn.label, name), 'ok')
        self.reload()


# =================================================================== 巨集
class MacrosPage(Page):
    """巨集頁：左邊巨集清單，中間動作清單，右邊錄製與手動加入。
    self.cur＝正在編輯的巨集，self.tasks＝它的動作（還沒儲存的修改也在這裡）。"""

    def __init__(self, master, app):
        Page.__init__(self, master, app)
        self.header(_t('巨集'), _t('錄一串按鍵動作，存在鍵盤裡，按一顆鍵就自動執行'), help_section=_t('巨集'))
        body = ttk.Frame(self, style='Bg.TFrame')
        body.pack(fill='both', expand=True)
        left = ttk.Frame(body, style='Card.TFrame', padding=T.px(10), width=T.px(290))
        left.pack(side='left', fill='y')
        left.pack_propagate(False)
        ttk.Label(left, text=_t('我的巨集'), style='Section.TLabel').pack(anchor='w')
        g2 = ttk.Frame(left)
        g2.pack(side='bottom', fill='x', pady=(6, 0))
        ttk.Button(g2, text=_t('匯入官方 .cms'), command=self.import_cms).grid(row=0, column=0, sticky='ew', padx=1)
        ttk.Button(g2, text=_t('匯出 .cms'), command=self.export_cms).grid(row=0, column=1, sticky='ew', padx=1)
        g2.columnconfigure(0, weight=1)
        g2.columnconfigure(1, weight=1)
        g = ttk.Frame(left)
        g.pack(side='bottom', fill='x')
        for i, (t, cmd, st) in enumerate(((_t('新增'), self.new, 'TButton'), (_t('複製'), self.dup, 'TButton'),
                                           (_t('刪除'), self.delete, 'Danger.TButton'))):
            ttk.Button(g, text=t, command=cmd, style=st).grid(row=0, column=i, sticky='ew', padx=1)
            g.columnconfigure(i, weight=1)
        self.lst = ttk.Treeview(left, columns=('n',), show='tree headings', selectmode='browse', height=18)
        self.lst.heading('#0', text=_t('名稱'))
        self.lst.heading('n', text=_t('動作數'))
        self.lst.column('#0', width=T.px(170))
        self.lst.column('n', width=T.px(60), anchor='center', stretch=False)
        self.lst.pack(fill='both', expand=True, pady=6)
        self.lst.bind('<<TreeviewSelect>>', lambda e: self.load_selected())

        right = ttk.Frame(body, style='Card.TFrame', padding=T.px(12))
        right.pack(side='left', fill='both', expand=True, padx=(T.px(8), 0))
        nr = ttk.Frame(right)
        nr.pack(fill='x')
        ttk.Label(nr, text=_t('名稱')).pack(side='left')
        self.name = tk.StringVar()
        ttk.Entry(nr, textvariable=self.name, width=24).pack(side='left', padx=6)
        ttk.Button(nr, text=_t('儲存'), style='Accent.TButton', command=self.save).pack(side='left')
        self.dirty_lb = tk.Label(nr, text='', bg=T.PANEL, fg=T.WARN, font=T.font(10))
        self.dirty_lb.pack(side='left', padx=8)
        # 下方說明先放，視窗矮的時候縮的是動作清單
        T.wrap_label(right, _t('用法：建好巨集後，到「按鍵設定」點一顆鍵 → 右邊「巨集」分頁 → 選巨集、選執行方式 → 寫入鍵盤。'
                            '錄製時請讓本視窗保持在最前面；Win 鍵、Print Screen 這類系統會攔截的鍵，請用「手動加入」。'
                            '巨集改完要按「儲存」，再把用到它的層重新寫入鍵盤。'),
                     width=110).pack(side='bottom', anchor='w', pady=(6, 0), fill='x')
        self.msg = T.WrapTkLabel(right, text='', wrap_px=T.px(700), bg=T.PANEL, fg=T.MUTED, font=T.font(10),
                                 anchor='w')
        self.msg.pack(side='bottom', fill='x')
        T.fit_width(self.msg)
        mid = ttk.Frame(right)
        mid.pack(fill='both', expand=True, pady=8)
        side = ttk.Frame(mid, padding=(T.px(10), 0, 0, 0))
        side.pack(side='right', fill='y')
        lcol = ttk.Frame(mid)
        lcol.pack(side='left', fill='both', expand=True)
        e = ttk.Frame(lcol)
        e.pack(side='bottom', fill='x', pady=(4, 0))
        for i, (t, cmd) in enumerate(((_t('上移'), lambda: self.move(-1)), (_t('下移'), lambda: self.move(1)),
                                      (_t('刪除選取的動作'), self.del_steps), (_t('清空'), self.clear_steps))):
            ttk.Button(e, text=t, command=cmd).grid(row=0, column=i, sticky='ew', padx=1)
            e.columnconfigure(i, weight=1)
        self.steps = ttk.Treeview(lcol, columns=('d',), show='headings', selectmode='extended', height=16)
        self.steps.heading('d', text=_t('動作（由上往下執行；可以多選）'))
        self.steps.column('d', width=T.px(300))
        vs = ttk.Scrollbar(lcol, orient='vertical', command=self.steps.yview)
        self.steps.configure(yscrollcommand=vs.set)
        vs.pack(side='right', fill='y')
        self.steps.pack(side='left', fill='both', expand=True)
        # 錄製時按 Delete 是要錄這顆鍵，不是要刪動作
        self.steps.bind('<Delete>', lambda ev: None if self.recording else self.del_steps())
        ttk.Label(side, text=_t('錄製'), style='Section.TLabel').pack(anchor='w')
        self.rec_btn = ttk.Button(side, text=_t('● 開始錄製'), command=self.toggle_record)
        self.rec_btn.pack(fill='x', pady=2)
        self.rec_delay = tk.StringVar(value='real')
        ttk.Radiobutton(side, text=_t('記錄實際間隔'), variable=self.rec_delay, value='real').pack(anchor='w')
        r = ttk.Frame(side)
        r.pack(anchor='w')
        ttk.Radiobutton(r, text=_t('固定間隔'), variable=self.rec_delay, value='fixed').pack(side='left')
        self.fixed_ms = tk.IntVar(value=20)
        ttk.Spinbox(r, from_=0, to=5000, width=6, textvariable=self.fixed_ms).pack(side='left', padx=4)
        ttk.Label(r, text=_t('毫秒')).pack(side='left')
        ttk.Radiobutton(side, text=_t('不記錄間隔'), variable=self.rec_delay, value='none').pack(anchor='w')
        self.rec_lb = T.WrapTkLabel(side, text='', wrap_px=T.px(230), bg=T.PANEL, fg=T.BAD, font=T.font(10, True))
        self.rec_lb.pack(anchor='w', pady=4)
        ttk.Label(side, text=_t('手動加入'), style='Section.TLabel').pack(anchor='w', pady=(8, 2))
        self.keys = M.all_macro_keys()
        self.key_cb = ttk.Combobox(side, state='readonly', values=[M.key_display(k) for k in self.keys], height=18,
                                   width=16)
        self.key_cb.current(self.keys.index('"A"'))
        self.key_cb.pack(fill='x')
        b = ttk.Frame(side)
        b.pack(fill='x', pady=2)
        for i, (t, how) in enumerate(((_t('按一下'), 'tap'), (_t('按下'), 'down'), (_t('放開'), 'up'))):
            ttk.Button(b, text=t, command=lambda how=how: self.add_key(how)).grid(row=0, column=i, sticky='ew',
                                                                                  padx=1)
            b.columnconfigure(i, weight=1)
        d = ttk.Frame(side)
        d.pack(fill='x', pady=2)
        ttk.Label(d, text=_t('延遲')).pack(side='left')
        self.delay = tk.IntVar(value=50)
        ttk.Spinbox(d, from_=0, to=65535, width=7, textvariable=self.delay).pack(side='left', padx=4)
        ttk.Label(d, text=_t('毫秒')).pack(side='left')
        ttk.Button(d, text=_t('加入'), command=self.add_delay).pack(side='right')
        mm = ttk.Frame(side)
        mm.pack(fill='x', pady=2)
        for i, (t, sd) in enumerate(((_t('滑鼠左鍵（點一下）'), 'Left'), (_t('滑鼠右鍵（點一下）'), 'Right'))):
            ttk.Button(mm, text=t, command=lambda sd=sd: self.add_mouse(sd)).grid(row=0, column=i, sticky='ew',
                                                                                  padx=1)
            mm.columnconfigure(i, weight=1)
        self.cur = None
        self.tasks = []
        self.recording = False
        self._down = set()
        self._last_t = None
        self.refresh_list()

    def on_show(self):
        self.refresh_list()

    def refresh_list(self):
        """重新列出所有巨集。"""
        sel = self.cur['GUID'] if self.cur else None
        self.lst.delete(*self.lst.get_children())
        for m in sorted(self.app.store.macros().values(), key=lambda m: m['Name']):
            self.lst.insert('', 'end', iid=m['GUID'], text=m['Name'], values=(len(m['Tasks']),))
        if sel and self.lst.exists(sel):
            self.lst.selection_set(sel)

    def load_selected(self):
        """清單選了一個巨集：載入它的名稱和動作。"""
        s = self.lst.selection()
        if not s:
            return
        m = self.app.store.macros().get(s[0])
        if m is None:
            return
        if self.is_dirty():
            if m['GUID'] == self.cur['GUID']:
                return                  # 只是清單重新整理（例如切換頁面回來），保留還沒儲存的修改
            self.ask_save()
        self.cur = m
        self.name.set(m['Name'])
        self.tasks = list(m['Tasks'])
        self.show_tasks()
        self.dirty_lb.configure(text='')

    def is_dirty(self):
        """正在編輯的巨集有沒有還沒儲存的修改。"""
        return self.cur is not None and (list(self.tasks) != list(self.cur['Tasks'])
                                         or (self.name.get().strip() or self.cur['Name']) != self.cur['Name'])

    def _store_current(self):
        self.cur['Name'] = self.name.get().strip() or _t('未命名巨集')
        self.cur['Tasks'] = list(self.tasks)
        self.app.store.save_macro(self.cur)
        if self.lst.exists(self.cur['GUID']):
            self.lst.item(self.cur['GUID'], text=self.cur['Name'], values=(len(self.tasks),))

    def ask_save(self, cancel=False):
        """有還沒儲存的修改時問要不要存。cancel=True 時多一個「取消」；按取消回傳 False。"""
        if self.recording:
            self.stop_record()
        if not self.is_dirty():
            return True
        ask = messagebox.askyesnocancel if cancel else messagebox.askyesno
        r = ask(_t('巨集還沒儲存'), _t('巨集「%s」有修改還沒儲存，要儲存嗎？') % (self.name.get().strip() or self.cur['Name']))
        if r is None:
            return False
        if r:
            self._store_current()
        return True

    def confirm_close(self):
        return self.ask_save(cancel=True)

    def show_tasks(self):
        """重新列出動作，並檢查有沒有問題（太長、按下沒放開…）。"""
        self.steps.delete(*self.steps.get_children())
        for i, t in enumerate(self.tasks):
            self.steps.insert('', 'end', iid=str(i), values=('%3d. %s' % (i + 1, M.describe_task(t)),))
        probs = M.validate(self.tasks)
        if probs:
            self.msg.configure(text=_t('注意：') + _t('；').join(probs), fg=T.WARN)
        else:
            self.msg.configure(text=_t('共 %d 個動作（鍵盤上限 %d 個）') % (len(self.tasks), builder.MACRO_MAX_ACTIONS - 1),
                               fg=T.MUTED)

    def mark(self):
        """標示「還沒儲存」。"""
        self.dirty_lb.configure(text=_t('● 還沒儲存'))
        self.show_tasks()

    def ensure(self):
        """還沒有選巨集時自動建一個新的（直接開始錄製或加動作時）。"""
        if self.cur is None:
            self.new()

    def new(self):
        self.ask_save()
        m = M.new_macro(_t('新巨集 %d') % (len(self.app.store.macros()) + 1))
        self.app.store.save_macro(m)
        self.cur = m
        self.name.set(m['Name'])
        self.tasks = []
        self.refresh_list()
        self.lst.selection_set(m['GUID'])
        self.load_selected()

    def dup(self):
        if self.cur is None:
            return
        m = M.new_macro(self.cur['Name'] + _t(' 複製'))
        m['Tasks'] = list(self.cur['Tasks'])
        self.app.store.save_macro(m)
        self.refresh_list()
        self.lst.selection_set(m['GUID'])

    def delete(self):
        if self.cur is None:
            return
        users = self.app.store.macro_users(self.app.model, self.cur['GUID'])
        msg = _t('刪除巨集「%s」？') % self.cur['Name']
        if users:
            msg += _t('\n\n有 %d 顆鍵正在用它，刪除後那些鍵寫入時會出錯，需要重新指定。') % len(users)
        if not messagebox.askyesno(_t('刪除巨集'), msg):
            return
        self.app.store.delete_macro(self.cur['GUID'])
        self.cur = None
        self.tasks = []
        self.name.set('')
        self.show_tasks()
        self.refresh_list()

    def save(self):
        """儲存巨集。用到這個巨集的層要重新寫入鍵盤才會更新。"""
        self.ensure()
        self._store_current()
        self.name.set(self.cur['Name'])
        self.dirty_lb.configure(text='')
        self.refresh_list()
        self.app.toast(_t('巨集已儲存。用到它的層要重新寫入鍵盤才會更新。'), 'ok')

    def add(self, items):
        """在選取的動作後面（沒選時加在最後）插入動作。"""
        self.ensure()
        sel = self.steps.selection()
        pos = int(sel[-1]) + 1 if sel else len(self.tasks)
        for i, it in enumerate(items):
            self.tasks.insert(pos + i, it)
        self.mark()

    def add_key(self, how):
        i = self.key_cb.current()
        if i < 0:
            return
        k = self.keys[i]
        if how == 'tap':
            self.add([('KeyDown', k), ('Delay', '20'), ('KeyUp', k)])
        elif how == 'down':
            self.add([('KeyDown', k)])
        else:
            self.add([('KeyUp', k)])

    def add_delay(self):
        try:
            d = int(self.delay.get())
        except (ValueError, tk.TclError):
            d = 50
        self.add([('Delay', str(max(0, min(65535, d))))])

    def add_mouse(self, side):
        self.add([(side + 'Down', ''), ('Delay', '20'), (side + 'Up', '')])

    def move(self, d):
        sel = sorted(int(s) for s in self.steps.selection())
        if not sel:
            return
        if d < 0 and sel[0] == 0 or d > 0 and sel[-1] == len(self.tasks) - 1:
            return
        for i in (sel if d < 0 else reversed(sel)):
            self.tasks[i], self.tasks[i + d] = self.tasks[i + d], self.tasks[i]
        self.mark()
        for i in sel:
            self.steps.selection_add(str(i + d))

    def del_steps(self):
        sel = sorted((int(s) for s in self.steps.selection()), reverse=True)
        for i in sel:
            del self.tasks[i]
        self.mark()

    def clear_steps(self):
        if self.tasks and messagebox.askyesno(_t('清空'), _t('清空這個巨集的所有動作？')):
            self.tasks = []
            self.mark()

    # ---------------- 錄製
    def toggle_record(self):
        if self.recording:
            self.stop_record()
        else:
            self.start_record()

    def start_record(self):
        """開始錄製：攔截這個視窗收到的按鍵（Win 鍵這類被系統攔走的鍵錄不到）。"""
        self.ensure()
        self.recording = True
        self._down = set()
        self._last_t = None
        self.rec_btn.configure(text=_t('■ 停止錄製'))
        self.rec_lb.configure(text=_t('錄製中…請直接按鍵盤（滑鼠點「停止錄製」結束）'))
        top = self.winfo_toplevel()
        self._b1 = top.bind('<KeyPress>', self._on_press, add='+')
        self._b2 = top.bind('<KeyRelease>', self._on_release, add='+')
        self.steps.focus_set()

    def stop_record(self):
        """停止錄製；還按著沒放開的鍵自動補上「放開」。"""
        self.recording = False
        top = self.winfo_toplevel()
        top.unbind('<KeyPress>', self._b1)
        top.unbind('<KeyRelease>', self._b2)
        for k in list(self._down):
            self.tasks.append(('KeyUp', k))
        self._down = set()
        self.rec_btn.configure(text=_t('● 開始錄製'))
        self.rec_lb.configure(text='')
        self.mark()

    def _gap(self, t):
        """錄製時兩個動作之間要不要加延遲：照實際間隔、固定毫秒數、或不加。"""
        mode = self.rec_delay.get()
        if self._last_t is not None:
            if mode == 'real':
                ms = int(t - self._last_t)
                if ms > 0:
                    self.tasks.append(('Delay', str(min(ms, 65535))))
            elif mode == 'fixed':
                try:
                    self.tasks.append(('Delay', str(int(self.fixed_ms.get()))))
                except (ValueError, tk.TclError):
                    pass
        self._last_t = t

    def _on_press(self, e):
        if not self.recording:
            return
        n = M.name_from_tk_event(e.keysym, e.keycode)
        if n is None or n in self._down:
            return 'break'
        self._gap(e.time)
        self._down.add(n)
        self.tasks.append(('KeyDown', n))
        self.show_tasks()
        return 'break'

    def _on_release(self, e):
        if not self.recording:
            return
        n = M.name_from_tk_event(e.keysym, e.keycode)
        if n is None or n not in self._down:
            return 'break'
        self._gap(e.time)
        self._down.discard(n)
        self.tasks.append(('KeyUp', n))
        self.mark()
        return 'break'

    def on_hide(self):
        if self.recording:
            self.stop_record()

    # ---------------- 匯入匯出
    def import_cms(self):
        """匯入官方的 .cms 巨集檔（可以一次選好幾個）。"""
        paths = filedialog.askopenfilenames(title=_t('選擇官方巨集檔'), filetypes=[(_t('官方巨集'), '*.cms'), (_t('全部'), '*.*')])
        n = 0
        for p in paths:
            try:
                info = M.parse_cms_text(cmf.read_text(p))
                name = info['Name'] or os.path.splitext(os.path.basename(p))[0]
                m = M.new_macro(name)
                m['Tasks'] = info['tasks']
                self.app.store.save_macro(m)
                n += 1
            except Exception as e:  # noqa
                messagebox.showerror(_t('匯入失敗'), _t('%s：%s') % (os.path.basename(p), e))
        if n:
            self.refresh_list()
            self.app.toast(_t('匯入 %d 個巨集') % n, 'ok')

    def export_cms(self):
        """把目前的巨集存成官方 .cms 格式（官方驅動可以匯入）。"""
        if self.cur is None:
            return
        p = filedialog.asksaveasfilename(title=_t('匯出巨集'), defaultextension='.cms', initialfile=self.cur['Name'],
                                         filetypes=[(_t('官方巨集'), '*.cms')])
        if p:
            cmf.write_text(p, cmf.TYPE_MACRO, 'MACRO', M.to_cms_text(self.cur))
            self.app.toast(_t('已匯出（官方驅動也能匯入）'), 'ok')


# =================================================================== 燈光
class LightsPage(Page):
    """燈光頁。板載層右邊有三種模式（self.kind）：
      'lib'     這一層的燈效（燈效庫，實驗）
      'static'  每顆鍵自訂固定顏色（實驗，可以在鍵盤圖上拖曳塗色）
      'keyle'   按鍵觸發燈效（按某顆鍵時播放一次，官方有開放）
    選標準層時改成「Fn+- 循環的 5 個燈效」清單（build_standard）。
    鍵盤圖會播放燈效預覽（lighting.Player，每 50 毫秒一格）。"""

    def __init__(self, master, app):
        Page.__init__(self, master, app)
        self.mode = tk.IntVar(value=P.MODE_LAYER1)
        self.kind = tk.StringVar(value='lib')
        self.paint = '#ff3b30'
        self.player = None
        self._anim = None
        self.key_le_target = None
        self.header(_t('燈光'), _t('標準層 Fn+- 的燈效、按鍵觸發燈效，以及實驗性的每層燈效'), help_section=_t('燈光'))
        bar = ttk.Frame(self, style='Card.TFrame', padding=(10, 8))
        bar.pack(fill='x')
        self.seg = T.segmented(bar, ONBOARD + [(P.MODE_STANDARD, _t('標準層'))], self.mode, lambda v: self.reload())
        self.seg.pack(side='left')
        ttk.Button(bar, text=_t('寫入鍵盤'), style='Accent.TButton',
                   command=lambda: self.app.write_layer(self.mode.get())).pack(side='right')
        self.state_lb = tk.Label(bar, text='', bg=T.PANEL, fg=T.MUTED, font=T.font(10))
        self.state_lb.pack(side='right', padx=10)
        self.size_lb = tk.Label(bar, text='', bg=T.PANEL, fg=T.MUTED, font=T.font(10))
        self.size_lb.pack(side='right', padx=10)

        body = ttk.Frame(self, style='Bg.TFrame')
        body.pack(fill='both', expand=True, pady=(6, 0))
        self.right = ttk.Frame(body, style='Card.TFrame', padding=T.px(10), width=T.px(410))
        self.right.pack(side='right', fill='y', padx=(T.px(8), 0))
        self.right.pack_propagate(False)
        left = ttk.Frame(body, style='Card.TFrame', padding=T.px(6))
        left.pack(side='left', fill='both', expand=True)
        self.hint = T.WrapTkLabel(left, text='', wrap_px=T.px(600), bg=T.PANEL, fg=T.MUTED, font=T.font(10),
                                  anchor='w')
        self.hint.pack(side='bottom', fill='x', pady=(4, 0))
        T.fit_width(self.hint)
        self.kb = KeyboardCanvas(left, app.model, width=T.px(640), on_click=self.on_key, info_fn=self.key_info,
                                 hw_fn=app.hw)
        self.kb.pack(fill='both', expand=True)
        self.kb.bind('<B1-Motion>', self._drag, add='+')
        self.reload()

    def on_show(self):
        self.reload()

    def on_hide(self):
        self.stop_anim()

    def on_model_changed(self):
        self.kb.model = self.app.model
        self.reload()

    def profile(self):
        """目前正在編輯的那一層設定。"""
        return self.app.store.profile(self.app.model, self.mode.get())

    def save(self, prof):
        """存檔並更新上方的燈效資料大小。"""
        self.app.store.save_profile(self.app.model, self.mode.get(), prof)
        self.update_meta()

    def key_info(self, key):
        return {'label': key.label, 'main': '', 'text': '#e0e0e0'}

    # ---------------------------------------------------------- 動畫
    def stop_anim(self):
        """停止燈效預覽動畫。"""
        if self._anim:
            self.after_cancel(self._anim)
            self._anim = None
        self.player = None

    def start_anim(self, le_json, override=None):
        """開始播放某個燈效的預覽。override 是使用者改過的顏色。"""
        self.stop_anim()
        if not le_json:
            self.kb.set_led({})
            return
        self.player = L.Player(le_json, override)
        self.kb.set_led({})
        self._tick()

    def _tick(self):
        if self.player is None:
            return
        self.kb.update_led(self.player.next_frame())
        self._anim = self.after(50, self._tick)

    # ---------------------------------------------------------- 介面
    def clear_right(self):
        for w in self.right.winfo_children():
            w.destroy()

    def update_meta(self):
        """更新上方的寫入狀態和「燈效資料 x KB／127.5 KB」（太大時寫入會失敗）。"""
        t, col = self.state_text(self.mode.get())
        self.state_lb.configure(text=t, fg=col)
        try:
            blob, idx = builder.build_lights(self.profile(), self.app.le_lookup)
            n = len(blob) if blob else 0
            self.size_lb.configure(text=_t('燈效資料 %.1f KB／127.5 KB') % (n / 1024.0),
                                   fg=T.MUTED if n < 100 * 1024 else T.WARN)
        except builder.BuildError as e:
            self.size_lb.configure(text='⚠ ' + str(e), fg=T.BAD)

    def reload(self):
        """依選的層重建右邊的面板。"""
        self.seg.refresh()
        self.stop_anim()
        self.key_le_target = None
        self.clear_right()
        self.update_meta()
        if self.mode.get() == P.MODE_STANDARD:
            self.build_standard()
            return
        prof = self.profile()
        mle = S.mode_le(prof)
        self.kind.set('lib' if mle.get('GUID') else ('static' if 'LEData' in mle else 'lib'))
        r = self.right
        ttk.Label(r, text=_t('這一層的燈效'), style='Section.TLabel').pack(anchor='w')
        rb = ttk.Frame(r)
        rb.pack(fill='x', pady=4)
        ttk.Radiobutton(rb, text=_t('燈效庫（實驗）'), variable=self.kind, value='lib',
                        command=self.switch_kind).pack(side='left')
        ttk.Radiobutton(rb, text=_t('固定顏色（實驗）'), variable=self.kind, value='static',
                        command=self.switch_kind).pack(side='left', padx=T.px(6))
        ttk.Radiobutton(rb, text=_t('按鍵觸發'), variable=self.kind, value='keyle',
                        command=self.switch_kind).pack(side='left')
        T.Tooltip(rb, _t('「燈效庫」「固定顏色」：官方驅動對 GK87 Pro 沒有開放，寫入安全但鍵盤可能不顯示。\n'
                      '「按鍵觸發」：按某顆鍵時播放燈效，官方有開放。'))
        self.panel = ttk.Frame(r)
        self.panel.pack(fill='both', expand=True)
        self.switch_kind(initial=True)

    def switch_kind(self, initial=False):
        """切換右邊的三種模式。"""
        for w in self.panel.winfo_children():
            w.destroy()
        self.stop_anim()
        k = self.kind.get()
        if k == 'lib':
            self.build_lib()
        elif k == 'static':
            self.build_static(initial)
        else:
            self.build_keyle()

    # ---------------- 燈效庫
    def _le_tree(self, parent, height=14):
        tv = ttk.Treeview(parent, show='tree', height=height, selectmode='browse')
        vs = ttk.Scrollbar(parent, orient='vertical', command=tv.yview)
        tv.configure(yscrollcommand=vs.set)
        user = [x for x in self.app.lib.items if x.get('user')]
        rec = [x for x in self.app.lib.recommended() if not x.get('user')]
        if user:
            g = tv.insert('', 'end', text=_t('我匯入的燈效'), open=True)
            for x in user:
                tv.insert(g, 'end', iid='u' + x['GUID'], text=x['Name'])
        g = tv.insert('', 'end', text=_t('內建燈效'), open=True)
        for x in rec:
            if not tv.exists('u' + x['GUID']):
                tv.insert(g, 'end', iid='r' + x['GUID'], text=x['Name'])
        return tv, vs

    def build_lib(self):
        """燈效庫模式：清單＋預覽＋改顏色。"""
        p = self.panel
        prof = self.profile()
        mle = S.mode_le(prof)
        # 顏色區先放在下面，視窗矮的時候縮的是清單
        self.colors_fr = ttk.Frame(p)
        self.colors_fr.pack(side='bottom', fill='x', pady=(6, 0))
        fr = ttk.Frame(p)
        fr.pack(fill='both', expand=True, pady=4)
        tv, vs = self._le_tree(fr, 12)
        tv.pack(side='left', fill='both', expand=True)
        vs.pack(side='left', fill='y')
        cur = (mle.get('GUID') or '').upper()
        for pre in ('u', 'r', 'o'):
            if cur and tv.exists(pre + cur):
                tv.selection_set(pre + cur)
                tv.see(pre + cur)
                break

        def on_sel(e=None):
            s = tv.selection()
            if not s or s[0][0] not in 'uro':
                return
            guid = s[0][1:]
            le = self.app.lib.get(guid)
            if le is None:
                return
            prof = self.profile()
            m = S.mode_le(prof)
            m['GUID'] = le.get('GUID', guid)
            m['Name'] = self.app.lib.name(guid)
            m.pop('Params', None)
            m.pop('LEData', None)
            self.save(prof)
            self.start_anim(le)
            self.build_colors(le, None)
        tv.bind('<<TreeviewSelect>>', on_sel)
        if cur:
            le = self.app.lib.get(cur)
            ov = (mle.get('Params') or {}).get('LEConfigs')
            if le:
                self.start_anim(le, ov)
                self.build_colors(le, ov)
            else:
                ttk.Label(self.colors_fr, text=_t('找不到目前設定的燈效檔，請重新選一個。'), style='Muted.TLabel').pack()
        self.hint.configure(text=T.nb(_t('實驗功能：官方驅動對 GK87 Pro 沒有開放「這一層的燈效」，本程式照官方格式寫入（不會有危險），'
                                      '但鍵盤可能不顯示；寫入後可以按 Fn+- 切換燈效模式試試。左邊是模擬預覽，和實機略有差異。')))

    def build_colors(self, le, override):
        """列出燈效的每一組顏色，可以點色塊換顏色。"""
        for w in self.colors_fr.winfo_children():
            w.destroy()
        cfgs = le.get('LEConfigs') or []
        if not cfgs:
            return
        ttk.Label(self.colors_fr, text=_t('自訂顏色（共 %d 組）') % len(cfgs), style='Section.TLabel').pack(anchor='w')
        grid = ttk.Frame(self.colors_fr)
        grid.pack(fill='x', pady=4)
        kinds = {0: _t('固定'), 1: _t('彩虹'), 2: _t('呼吸')}
        for i, c in enumerate(cfgs[:24]):
            col = (override[i].get('Color') if override and i < len(override) else None) or c.get('Color')
            rgb = L.rgb_of(col)
            b = tk.Label(grid, text=kinds.get(int(c.get('Type') or 0), ''), bg=L.hex_rgb(rgb), width=5,
                         fg='#111' if sum(rgb) > 380 else '#eee', font=T.font(8), relief='flat', cursor='hand2')
            b.grid(row=i // 6, column=i % 6, padx=2, pady=2)
            b.bind('<Button-1>', lambda e, i=i: self.pick_color(i))
        row = ttk.Frame(self.colors_fr)
        row.pack(fill='x')
        ttk.Button(row, text=_t('全部改成同一色'), command=self.all_one_color).pack(side='left')
        ttk.Button(row, text=_t('恢復原本顏色'), command=self.reset_colors).pack(side='left', padx=6)
        if len(cfgs) > 24:
            ttk.Label(self.colors_fr, text=_t('（只列出前 24 組）'), style='Muted.TLabel').pack(anchor='w')

    def _override(self, le):
        prof = self.profile()
        m = S.mode_le(prof)
        ov = (m.get('Params') or {}).get('LEConfigs')
        cfgs = le.get('LEConfigs') or []
        if not ov or len(ov) != len(cfgs):
            ov = [{'Color': c.get('Color', '0xffffff')} for c in cfgs]
        return prof, m, ov

    def pick_color(self, i):
        guid = S.mode_le(self.profile()).get('GUID')
        le = self.app.lib.get(guid)
        if not le:
            return
        prof, m, ov = self._override(le)
        res = colorchooser.askcolor(color=L.hex_rgb(L.rgb_of(ov[i]['Color'])), title=_t('第 %d 組顏色') % (i + 1))
        if not res or not res[1]:
            return
        ov[i] = {'Color': '0x' + res[1][1:].lower()}
        m['Params'] = {'LEConfigs': ov}
        self.save(prof)
        self.start_anim(le, ov)
        self.build_colors(le, ov)

    def all_one_color(self):
        guid = S.mode_le(self.profile()).get('GUID')
        le = self.app.lib.get(guid)
        if not le:
            return
        res = colorchooser.askcolor(title=_t('全部改成這個顏色'))
        if not res or not res[1]:
            return
        prof, m, ov = self._override(le)
        ov = [{'Color': '0x' + res[1][1:].lower()} for _ in ov]
        m['Params'] = {'LEConfigs': ov}
        self.save(prof)
        self.start_anim(le, ov)
        self.build_colors(le, ov)

    def reset_colors(self):
        prof = self.profile()
        m = S.mode_le(prof)
        m.pop('Params', None)
        self.save(prof)
        le = self.app.lib.get(m.get('GUID'))
        if le:
            self.start_anim(le)
            self.build_colors(le, None)

    # ---------------- 自訂固定顏色
    def build_static(self, initial=False):
        """固定顏色模式：選顏色後在鍵盤圖上點或拖曳塗色。"""
        prof = self.profile()
        m = S.mode_le(prof)
        if not initial or 'LEData' not in m or m.get('GUID'):
            if m.get('GUID') or 'LEData' not in m:
                if m.get('GUID') and not initial:
                    pass
            m['GUID'] = ''
            m['Name'] = _t('自訂固定顏色')
            m.setdefault('LEData', {})
            m.pop('Params', None)
            self.save(prof)
        p = self.panel
        ttk.Label(p, text=_t('畫筆顏色'), style='Section.TLabel').pack(anchor='w', pady=(6, 2))
        row = ttk.Frame(p)
        row.pack(fill='x')
        self.swatch = tk.Label(row, text=_t('　　'), bg=self.paint, width=6, relief='flat')
        self.swatch.pack(side='left')
        ttk.Button(row, text=_t('選顏色…'), command=self.choose_paint).pack(side='left', padx=6)
        self.erase = tk.IntVar(value=0)
        ttk.Checkbutton(row, text=_t('橡皮擦（關燈）'), variable=self.erase).pack(side='left')
        pal = ttk.Frame(p)
        pal.pack(fill='x', pady=4)
        for i, c in enumerate(('#ff3b30', '#ff9500', '#ffcc00', '#34c759', '#00c7be', '#30b0ff', '#5856d6',
                               '#af52de', '#ff2d55', '#ffffff', '#e8b443', '#8e8e93')):
            b = tk.Label(pal, bg=c, cursor='hand2', text=' ')
            b.grid(row=i // 6, column=i % 6, sticky='ew', padx=1, pady=1, ipady=T.px(3))
            pal.columnconfigure(i % 6, weight=1)
            b.bind('<Button-1>', lambda e, c=c: self.set_paint(c))
        ttk.Label(p, text=_t('快速選擇'), style='Section.TLabel').pack(anchor='w', pady=(10, 2))
        q = ttk.Frame(p)
        q.pack(fill='x')
        for i, (t, locs) in enumerate(self.app.model.light_rows()):
            ttk.Button(q, text=t, command=lambda g=locs: self.paint_locs(g)).grid(row=i // 3, column=i % 3,
                                                                                  sticky='ew', padx=1, pady=1)
        q2 = ttk.Frame(p)
        q2.pack(fill='x', pady=4)
        ttk.Button(q2, text=_t('全部塗滿'), command=lambda: self.paint_locs([k.loc for k in self.app.model.keys])).pack(
            side='left')
        ttk.Button(q2, text=_t('全部清除'), command=self.clear_static).pack(side='left', padx=6)
        T.wrap_label(p, _t('在左邊鍵盤上點一下（或按住拖曳）就會上色。只有一般按鍵位置有燈；旋鈕位置的格子沒有燈。'),
                     width=44).pack(anchor='w', pady=(10, 0), fill='x')
        self.hint.configure(text=T.nb(_t('自訂固定顏色（實驗功能，官方驅動對 GK87 Pro 沒有開放）：每顆鍵一個顏色，不會動。'
                                      '寫入後如果燈沒變，按 Fn+- 切換燈效模式試試。')))
        self.show_static()

    def show_static(self):
        m = S.mode_le(self.profile())
        self.kb.set_led(L.static_frame(m.get('LEData')))

    def set_paint(self, c):
        self.paint = c
        self.erase.set(0)
        self.swatch.configure(bg=c)

    def choose_paint(self):
        res = colorchooser.askcolor(color=self.paint, title=_t('畫筆顏色'))
        if res and res[1]:
            self.set_paint(res[1])

    def paint_locs(self, locs):
        """把這些燈位置塗成目前選的顏色並存檔。"""
        prof = self.profile()
        m = S.mode_le(prof)
        d = m.setdefault('LEData', {})
        for loc in locs:
            if self.erase.get():
                d.pop(str(loc), None)
            else:
                d[str(loc)] = '0x' + self.paint[1:].lower()
        self.save(prof)
        self.show_static()

    def clear_static(self):
        prof = self.profile()
        S.mode_le(prof)['LEData'] = {}
        self.save(prof)
        self.show_static()

    def _drag(self, e):
        """在鍵盤圖上按住拖曳：一路塗色。"""
        if self.kind.get() != 'static' or self.mode.get() == P.MODE_STANDARD:
            return
        k = self.kb.key_at(e.x, e.y)
        if k is not None and (k.knob_of is None or (k.knob_role == 'key' and not self.kb.knob_installed(k))):
            m = S.mode_le(self.profile())
            cur = (m.get('LEData') or {}).get(str(k.loc))
            want = None if self.erase.get() else '0x' + self.paint[1:].lower()
            if cur != want:
                self.paint_locs([k.loc])

    # ---------------- 按鍵觸發燈效
    def build_keyle(self):
        """按鍵觸發模式：先點鍵盤上的鍵，再選要播放的燈效。"""
        p = self.panel
        T.wrap_label(p, _t('先在左邊鍵盤點一顆鍵，再從下面選「按這顆鍵時要播放的燈效」。'
                        '最適合用「漸亮」「星光閃耀」這類短效果。'), width=44).pack(anchor='w', pady=(6, 4), fill='x')
        self.kle_title = ttk.Label(p, text=_t('還沒選鍵'), style='Title.TLabel')
        self.kle_title.pack(anchor='w')
        fr = ttk.Frame(p)
        fr.pack(fill='both', expand=True, pady=4)
        tv, vs = self._le_tree(fr, 9)
        tv.pack(side='left', fill='both', expand=True)
        vs.pack(side='left', fill='y')
        self.kle_tree = tv

        def on_sel(e=None):
            s = tv.selection()
            if not s or s[0][0] not in 'uro' or self.key_le_target is None:
                return
            guid = s[0][1:]
            le = self.app.lib.get(guid)
            prof = self.profile()
            S.set_key_le(prof, self.key_le_target.logic, le.get('GUID', guid) if le else guid, self.app.lib.name(guid))
            self.save(prof)
            self.start_anim(le)
            self.list_keyle()
        tv.bind('<<TreeviewSelect>>', on_sel)
        ttk.Button(p, text=_t('取消這顆鍵的觸發燈效'), command=self.clear_keyle).pack(anchor='w')
        ttk.Label(p, text=_t('目前有觸發燈效的鍵'), style='Section.TLabel').pack(anchor='w', pady=(8, 2))
        self.kle_list = T.WrapTkLabel(p, text='', wrap_px=T.px(380), bg=T.PANEL, fg=T.TEXT, font=T.font(10),
                                      anchor='w')
        self.kle_list.pack(anchor='w', fill='x')
        T.fit_width(self.kle_list)
        self.list_keyle()
        self.hint.configure(text=_t('按鍵觸發燈效（官方有開放）：按下指定的鍵時播放一次。點鍵盤上的鍵來選擇。'))
        self.kb.set_led({})

    def list_keyle(self):
        """列出目前有設定觸發燈效的鍵。"""
        prof = self.profile()
        items = []
        for ks in prof.get('KeySet') or []:
            g = (ks.get('KeyLE') or {}).get('GUID')
            if g:
                items.append(_t('%s：%s') % (self.app.model.key_name(int(ks['Index'])), self.app.lib.name(g)))
        self.kle_list.configure(text='\n'.join(items) if items else _t('（沒有）'))

    def clear_keyle(self):
        if self.key_le_target is None:
            return
        prof = self.profile()
        S.set_key_le(prof, self.key_le_target.logic, '', '')
        self.save(prof)
        self.list_keyle()

    def on_key(self, key, event=None):
        """點了鍵盤圖上的鍵：依目前模式塗色或選取要設定觸發燈效的鍵。"""
        if key == SCREEN_BLOCK:
            self.app.toast(_t('螢幕那一塊沒有鍵盤燈（螢幕的亮度要在螢幕選單裡調，見「螢幕」頁）'), 'info')
            return
        if self.mode.get() == P.MODE_STANDARD:
            return
        k = self.kind.get()
        if k == 'static':
            if key.knob_of is not None and (key.knob_role != 'key' or self.kb.knob_installed(key)):
                self.app.toast(_t('裝著旋鈕的位置沒有燈'), 'info')
                return
            self.paint_locs([key.loc])
        elif k == 'keyle':
            if key.knob_of is not None:
                key = key.knob_of.key or key
            self.key_le_target = key
            self.kb.set_selected([key])
            g = S.get_key_le(self.profile(), key.logic)
            self.kle_title.configure(text=_t('%s：%s') % (key.zh, self.app.lib.name(g) if g else _t('沒有觸發燈效')))
            if g:
                self.start_anim(self.app.lib.get(g))

    # ---------------- 標準層
    def build_standard(self):
        """標準層：Fn+- 循環切換的 5 個燈效（模式 1～5），每個都可以換成燈效庫裡的效果。"""
        r = self.right
        prof = self.profile()
        ttk.Label(r, text=_t('標準層的燈效清單'), style='Section.TLabel').pack(anchor='w')
        T.wrap_label(r, _t('標準層的按鍵不能改，但 Fn+- 循環切換的燈效（最多 5 個）可以換成燈效庫裡的效果'
                        '（官方驅動也開放這個功能）。空白的格子不會寫入。'), width=44).pack(anchor='w', pady=4, fill='x')
        lst = prof.get('DriverLE')
        if not isinstance(lst, list):
            lst = prof['DriverLE'] = []
        while len(lst) < 5:
            lst.append({'GUID': '', 'Name': ''})
        items = [('', _t('（空白）'))] + [(x['GUID'], x['Name']) for x in self.app.lib.recommended()]
        cur = [(d.get('GUID') or '') for d in lst]
        for g in cur:      # 以前選過、現在清單沒有的燈效也要能顯示
            if g and not any(gg.upper() == g.upper() for gg, _ in items):
                items.append((g, self.app.lib.name(g)))
        names = [n for _, n in items]
        self.std_cbs = []
        for i in range(5):
            row = ttk.Frame(r)
            row.pack(fill='x', pady=3)
            ttk.Label(row, text=_t('模式 %d') % (i + 1), width=8).pack(side='left')
            cb = ttk.Combobox(row, state='readonly', values=names, height=18)
            g = (lst[i].get('GUID') or '').upper()
            idx = next((j for j, (gg, _) in enumerate(items) if gg.upper() == g), 0)
            cb.current(idx)
            cb.pack(side='left', fill='x', expand=True)
            cb.bind('<<ComboboxSelected>>', lambda e, i=i, cb=cb: self.std_set(i, items[cb.current()]))
            ttk.Button(row, text=_t('預覽'), command=lambda i=i: self.std_preview(i)).pack(side='left', padx=4)
        self.save(prof)
        self.hint.configure(text=T.nb(_t('寫入後，在標準層按 Fn+- 切換燈效模式 1～5，就是這裡設定的 5 個燈效'
                                      '（說明書與官方驅動寫的用法）。左邊預覽和實機略有差異。')))
        self.kb.set_led({})

    def std_set(self, i, item):
        prof = self.profile()
        lst = prof['DriverLE']
        guid, name = item
        le = self.app.lib.get(guid) if guid else None
        lst[i] = {'GUID': le.get('GUID', guid) if le else '', 'Name': name if guid else ''}
        self.save(prof)
        if le:
            self.start_anim(le)

    def std_preview(self, i):
        g = (self.profile().get('DriverLE') or [{}] * 5)[i].get('GUID')
        if g:
            self.start_anim(self.app.lib.get(g))


# =================================================================== 說明
class ManualPage(Page):
    """功能說明頁：左邊段落目錄，右邊全文（文字內容在 manual.py），上方搜尋。"""

    def __init__(self, master, app):
        Page.__init__(self, master, app)
        h = self.header(_t('功能說明'), _t('所有說明都在這裡：硬體、組合鍵、隱藏功能、螢幕、常見問題'))
        ttk.Button(h, text=_t('匯出成網頁（可列印）'), command=self.export).pack(side='right')
        sr = ttk.Frame(self, style='Card.TFrame', padding=(T.px(8), T.px(6)))
        sr.pack(fill='x', pady=(0, 4))
        ttk.Label(sr, text=_t('搜尋說明')).pack(side='left')
        self.q = tk.StringVar()
        qe = ttk.Entry(sr, textvariable=self.q, width=30)
        qe.pack(side='left', padx=6)
        qe.bind('<Return>', lambda e: self.find())
        ttk.Button(sr, text=_t('找下一個'), command=self.find).pack(side='left')
        self.find_lb = ttk.Label(sr, text=_t('例如：亮度、旋鈕、Fn+Esc、巨集、找不到鍵盤'), style='Muted.TLabel')
        self.find_lb.pack(side='left', padx=10)
        fr = ttk.Frame(self, style='Card.TFrame', padding=4)
        fr.pack(fill='both', expand=True)
        nav = tk.Listbox(fr, bg=T.PANEL2, fg=T.TEXT, selectbackground=T.ACCENT, selectforeground='#111',
                         font=T.font(10), width=27, borderwidth=0, highlightthickness=0, activestyle='none')
        nav.pack(side='left', fill='y', padx=(4, 6), pady=4)
        txt = tk.Text(fr, bg=T.PANEL, fg=T.TEXT, wrap='word' if LANG == 'en' else 'char', font=T.font(11), borderwidth=0, padx=T.px(18),
                      pady=T.px(10),
                      spacing1=3, spacing3=3, insertbackground=T.TEXT, highlightthickness=0)
        vs = ttk.Scrollbar(fr, orient='vertical', command=txt.yview)
        txt.configure(yscrollcommand=vs.set)
        txt.pack(side='left', fill='both', expand=True)
        vs.pack(side='left', fill='y')
        txt.tag_configure('h', font=T.font(15, True), foreground=T.ACCENT, spacing1=16, spacing3=6)
        txt.tag_configure('note', background='#2e2a1f', foreground='#f3dfae', lmargin1=10, lmargin2=10)
        txt.tag_configure('th', font=T.font(10, True), foreground=T.ACCENT)
        txt.tag_configure('td', lmargin1=0, lmargin2=T.px(40))
        txt.tag_configure('note', background='#2e2a1f', foreground='#f3dfae', lmargin1=T.px(10), lmargin2=T.px(10))
        marks = []
        for sec, items in MAN.SECTIONS:
            marks.append(txt.index('end-1c'))
            nav.insert('end', sec)
            txt.insert('end', sec + '\n', 'h')
            for it in items:
                if it[0] == 'p':
                    txt.insert('end', it[1] + '\n')
                elif it[0] == 'note':
                    txt.insert('end', _t('提醒：') + it[1] + '\n', 'note')
                elif it[0] == 'table':
                    head, rows = it[1], it[2]
                    for row in rows:
                        txt.insert('end', '• ' + row[0] + '\n', 'th')
                        rest = row[1:]
                        for hname, cell in zip(head[1:], rest):
                            txt.insert('end', _t('    %s：%s\n') % (hname, cell), 'td')
            txt.insert('end', '\n')
        txt.configure(state='disabled')
        txt.tag_configure('hit', background=T.ACCENT, foreground='#111111')
        self.nav, self.txt, self.marks = nav, txt, marks
        self._last = '1.0'

        def go(e=None):
            s = nav.curselection()
            if s:
                txt.see(marks[s[0]])
                txt.yview(marks[s[0]])
        nav.bind('<<ListboxSelect>>', go)

    def goto(self, section):
        """捲到某一段（標題開頭相同或包含這段文字就算）。找到回傳 True。"""
        titles = [sec for sec, _ in MAN.SECTIONS]
        for i, sec in enumerate(titles):
            if sec == section or (section not in titles and section in sec):
                self.nav.selection_clear(0, 'end')
                self.nav.selection_set(i)
                self.nav.see(i)
                self.txt.yview(self.marks[i])
                return True
        return False

    def find(self):
        """搜尋：從上次找到的位置往下找，找到底再從頭找。"""
        q = self.q.get().strip()
        txt = self.txt
        txt.tag_remove('hit', '1.0', 'end')
        if not q:
            return
        pos = txt.search(q, self._last, stopindex='end', nocase=True)
        if not pos:
            pos = txt.search(q, '1.0', stopindex='end', nocase=True)
        if not pos:
            self.find_lb.configure(text=_t('找不到「%s」') % q)
            return
        end = '%s+%dc' % (pos, len(q))
        txt.tag_add('hit', pos, end)
        txt.see(pos)
        self._last = end
        self.find_lb.configure(text=_t('找到了（再按一次找下一個）'))

    def export(self):
        """把說明匯出成可以列印的網頁。"""
        p = filedialog.asksaveasfilename(title=_t('匯出說明'), defaultextension='.html', initialfile=_t('GK87Pro功能說明.html'),
                                         filetypes=[(_t('網頁'), '*.html')])
        if p:
            with open(p, 'w', encoding='utf-8') as f:
                f.write(MAN.to_html())
            self.app.toast(_t('已匯出：%s') % p, 'ok')


# =================================================================== 備份
class BackupPage(Page):
    """備份與匯入：匯出／匯入全部設定、從官方驅動匯入、匯入官方燈效檔、自動備份清單與還原。"""

    def __init__(self, master, app):
        Page.__init__(self, master, app)
        self.header(_t('備份與匯入'), '', help_section=_t('備份與匯入'))
        c = self.card()
        ttk.Label(c, text=_t('整份設定'), style='Section.TLabel').pack(anchor='w')
        r = ttk.Frame(c)
        r.pack(anchor='w', pady=6)
        ttk.Button(r, text=_t('匯出全部設定（一個檔案）…'), command=self.export).pack(side='left')
        ttk.Button(r, text=_t('匯入設定檔…'), command=self.import_).pack(side='left', padx=6)
        ttk.Button(r, text=_t('開啟使用者資料資料夾'), command=lambda: open_folder(self.app.store.root)).pack(side='left')
        T.wrap_label(c, _t('匯出的檔案包含三個板載層、標準層燈效，以及用到的巨集。匯入後要再「寫入鍵盤」才會生效。'),
                     width=110).pack(anchor='w', fill='x')
        c2 = self.card()
        ttk.Label(c2, text=_t('從官方驅動搬過來'), style='Section.TLabel').pack(anchor='w')
        T.wrap_label(c2, _t('讀取官方 GK6+ 存在這台電腦裡的設定（%APPDATA%\\GK6XPlus-CMS）：各層按鍵、巨集、自訂燈效。'
                         '匯入前會先備份本程式目前的設定。\n'
                         '只想要原廠燈效、不想動按鍵設定的話，按「只匯入原廠燈效」。'), width=110).pack(anchor='w', pady=4, fill='x')
        r2 = ttk.Frame(c2)
        r2.pack(anchor='w')
        ttk.Button(r2, text=_t('從官方驅動匯入'), command=self.import_official).pack(side='left')
        ttk.Button(r2, text=_t('只匯入原廠燈效'), command=self.import_effects).pack(side='left', padx=6)
        ttk.Button(r2, text=_t('匯入燈效檔（.le）…'), command=self.import_le).pack(side='left')
        c3 = self.card(fill='both', expand=True, pady=5)
        ttk.Label(c3, text=_t('自動備份（每次寫入、恢復預設、匯入前都會存一份，保留最近 60 份）'), style='Section.TLabel').pack(
            anchor='w')
        ttk.Button(c3, text=_t('還原選取的備份'), command=self.restore).pack(side='bottom', anchor='w')
        fr = ttk.Frame(c3)
        fr.pack(fill='both', expand=True, pady=6)
        self.tv = ttk.Treeview(fr, columns=('t', 'l', 'r'), show='headings', height=5)
        for col, t, w in (('t', _t('時間'), 170), ('l', _t('層'), 160), ('r', _t('原因'), 160)):
            self.tv.heading(col, text=t)
            self.tv.column(col, width=T.px(w))
        vs = ttk.Scrollbar(fr, orient='vertical', command=self.tv.yview)
        self.tv.configure(yscrollcommand=vs.set)
        vs.pack(side='right', fill='y')
        self.tv.pack(side='left', fill='both', expand=True)
        self.tv.bind('<Double-1>', lambda e: self.restore())

    def on_show(self):
        self.tv.delete(*self.tv.get_children())
        for f in self.app.store.list_backups(self.app.model):
            base = os.path.basename(f)[:-5].split('_')
            if len(base) < 4:
                continue
            stamp, mid, layer, reason = base[0], base[1], base[2], '_'.join(base[3:])
            mode = next((m for m, n in S.LAYER_FILES.items() if n == layer), None)
            t = '%s-%s-%s %s:%s' % (stamp[:4], stamp[4:6], stamp[6:8], stamp[9:11], stamp[11:13])
            self.tv.insert('', 'end', iid=f, values=(t, S.LAYER_TITLES.get(mode, layer), _t(reason)))

    def export(self):
        p = filedialog.asksaveasfilename(title=_t('匯出設定'), defaultextension='.json', initialfile=_t('GK87Pro設定.json'),
                                         filetypes=[(_t('設定檔'), '*.json')])
        if p:
            self.app.store.export_bundle(p, self.app.model)
            self.app.toast(_t('已匯出'), 'ok')

    def import_(self):
        p = filedialog.askopenfilename(title=_t('匯入設定'), filetypes=[(_t('設定檔'), '*.json')])
        if not p:
            return
        mid = self.app.store.bundle_model(p)
        if mid is not None and int(mid) != self.app.model.id and not messagebox.askyesno(
                _t('型號不同'), _t('這個檔案是型號 %s 的設定，你現在的是 %s，按鍵位置可能對不上。還是要匯入嗎？')
                % (mid, self.app.model.id), icon='warning', default='no'):
            return
        try:
            for mode in S.LAYER_FILES:
                self.app.store.backup(self.app.model, mode, self.app.store.profile(self.app.model, mode), '匯入前')
            n, nm = self.app.store.import_bundle(p, self.app.model)
            fixed = self._repair_effects()
            self.app.refresh_all()
            messagebox.showinfo(_t('匯入完成'), _t('匯入 %d 層設定、%d 個巨集。%s\n要再寫入鍵盤才會生效。') % (n, nm, fixed))
        except Exception as e:  # noqa
            messagebox.showerror(_t('匯入失敗'), str(e))

    def _repair_effects(self):
        """匯入的設定如果用到這台電腦沒有的燈效，換成內建燈效；有換的話回傳一段說明。"""
        n = 0
        for mode in S.LAYER_FILES:
            prof = self.app.store.profile(self.app.model, mode)
            c = self.app.lib.repair(prof, self.app.model.default_profile(mode))
            if c:
                self.app.store.save_profile(self.app.model, mode, prof)
                n += c
        return _t('\n\n有 %d 個燈效這台電腦沒有，已改用內建燈效（可以到「燈光」頁換）。') % n if n else ''

    def import_official(self):
        try:
            rep = self.app.store.import_official(self.app.model)
        except Exception as e:  # noqa
            messagebox.showerror(_t('匯入失敗'), str(e))
            return
        self.app.lib.load_user_effects()
        msg = _t('層：%s\n巨集：%d 個\n燈效：%d 個') % (_t('、').join(rep['layers']) or _t('沒有找到這個型號的設定'),
                                             rep['macros'], rep['effects'])
        if rep['problems']:
            msg += _t('\n\n無法讀取：\n') + '\n'.join(rep['problems'][:10])
        msg += self._repair_effects()
        messagebox.showinfo(_t('從官方驅動匯入'), msg + _t('\n\n要再寫入鍵盤才會生效。'))
        self.app.refresh_all()

    def import_effects(self):
        """只從官方驅動匯入原廠燈效（不動按鍵、巨集）。先找官方驅動的使用者資料夾，沒有再請使用者選 app.asar。"""
        path = OFX.appdata_dir()
        found = []
        if os.path.isdir(path):
            try:
                found, bad = OFX.read_effects(path)
            except (OSError, ValueError):
                found = []
        if not found:
            messagebox.showinfo(_t('匯入原廠燈效'), _t('在官方驅動的使用者資料夾裡沒有找到燈效。\n\n'
                                              '接下來請選官方驅動安裝資料夾裡的檔案：\nGK6+ → resources → app.asar'))
            path = filedialog.askopenfilename(title=_t('選擇官方驅動的 app.asar'), filetypes=[('app.asar', '*.asar'),
                                                                                (_t('全部'), '*.*')])
            if not path:
                return
            try:
                found, bad = OFX.read_effects(path)
            except (OSError, ValueError) as e:
                messagebox.showerror(_t('匯入失敗'), str(e))
                return
        n = 0
        for le in found:
            try:
                builder._compile_le(le, 512)       # 先檢查能不能寫進鍵盤
                self.app.lib.add_user_effect(le)
                n += 1
            except (ValueError, OSError, builder.BuildError):
                bad.append(le['Name'])
        msg = _t('匯入 %d 個原廠燈效，放在「燈光」頁的「我匯入的燈效」。') % n
        if bad:
            msg += _t('\n\n有 %d 個讀不了，已略過。') % len(bad)
        messagebox.showinfo(_t('匯入原廠燈效'), msg)

    def import_le(self):
        paths = filedialog.askopenfilenames(title=_t('選擇官方燈效檔'), filetypes=[(_t('官方燈效'), '*.le')])
        n = 0
        for p in paths:
            try:
                j = json.loads(cmf.read_text(p))
                j.setdefault('GUID', os.path.splitext(os.path.basename(p))[0])
                j.setdefault('Name', os.path.splitext(os.path.basename(p))[0])
                builder._compile_le(j, 512)   # 先檢查能不能轉
                self.app.lib.add_user_effect(j)
                n += 1
            except Exception as e:  # noqa
                messagebox.showerror(_t('匯入失敗'), _t('%s：%s') % (os.path.basename(p), e))
        if n:
            self.app.toast(_t('匯入 %d 個燈效（在「燈光」頁的「我匯入的燈效」）') % n, 'ok')

    def restore(self):
        """還原選取的備份（目前的設定會先另存一份），備份裡的巨集如果已經被刪掉也會補回來。"""
        s = self.tv.selection()
        if not s:
            return
        try:
            with open(s[0], encoding='utf-8') as f:
                b = json.load(f)
            mode = int(b['mode'])
            if not messagebox.askyesno(_t('還原備份'), _t('把「%s」還原成這份備份？（目前的設定會先另存一份）')
                                                % S.LAYER_TITLES.get(mode, mode)):
                return
            self.app.store.backup(self.app.model, mode, self.app.store.profile(self.app.model, mode), '還原前')
            for g, m in (b.get('macros') or {}).items():
                if m and g not in self.app.store.macros():
                    m['Tasks'] = [tuple(t) for t in m.get('Tasks', [])]
                    self.app.store.save_macro(m)
            self.app.store.save_profile(self.app.model, mode, b['profile'])
            fixed = self._repair_effects().strip()
            self.app.refresh_all()
            self.app.toast(_t('已還原（要再寫入鍵盤才會生效）。') + fixed, 'ok', 12000)
        except Exception as e:  # noqa
            messagebox.showerror(_t('還原失敗'), str(e))


# =================================================================== 診斷
class DiagPage(Page):
    """診斷頁：選 USB 存取方式、列出電腦看到的小呆蟲裝置、只讀測試、通訊記錄。"""

    def __init__(self, master, app):
        Page.__init__(self, master, app)
        self.header(_t('診斷'), _t('連不上時看這裡'), help_section=_t('診斷與常見問題'))
        c = self.card()
        ttk.Label(c, text=_t('USB 存取方式'), style='Section.TLabel').pack(anchor='w')
        self.be_var = tk.StringVar(value=app.store.settings.get('backend', 'auto'))
        r = ttk.Frame(c)
        r.pack(anchor='w', pady=4)
        ttk.Radiobutton(r, text=_t('自動'), variable=self.be_var, value='auto', command=self.set_be).pack(side='left')
        self.be_lbls = ttk.Frame(c)
        self.be_lbls.pack(anchor='w')
        for name, be, err in hidio.available_backends():
            rr = ttk.Frame(self.be_lbls)
            rr.pack(anchor='w')
            ttk.Radiobutton(rr, text=_t(name), variable=self.be_var, value=name, command=self.set_be,
                            state='normal' if be else 'disabled').pack(side='left')
            ttk.Label(rr, text=_t('可用') if be else _t('不可用：%s') % err, style='Muted.TLabel').pack(side='left', padx=6)
        r2 = ttk.Frame(c)
        r2.pack(anchor='w', pady=(8, 0))
        ttk.Button(r2, text=_t('列出小呆蟲的 USB 裝置'), command=self.scan).pack(side='left')
        ttk.Button(r2, text=_t('只讀測試（查版本、型號）'), command=self.test).pack(side='left', padx=6)
        ttk.Button(r2, text=_t('儲存記錄…'), command=self.save_log).pack(side='left')
        c2 = self.card(fill='both', expand=True, pady=5)
        ttk.Label(c2, text=_t('通訊記錄'), style='Section.TLabel').pack(anchor='w')
        fr = ttk.Frame(c2)
        fr.pack(fill='both', expand=True, pady=4)
        self.txt = tk.Text(fr, bg='#11131a', fg='#cfd3dc', font=('Consolas', 9), wrap='none', borderwidth=0,
                           insertbackground=T.TEXT)
        vs = ttk.Scrollbar(fr, orient='vertical', command=self.txt.yview)
        self.txt.configure(yscrollcommand=vs.set)
        self.txt.pack(side='left', fill='both', expand=True)
        vs.pack(side='left', fill='y')
        for line in app.log_lines:
            self.txt.insert('end', line + '\n')

    def set_be(self):
        """選擇 USB 存取方式（下次連線時生效）。"""
        self.app.store.settings['backend'] = self.be_var.get()
        self.app.store.save_settings()
        self.app.toast(_t('下次連線時使用：%s') % (_t('自動') if self.be_var.get() == 'auto' else _t(self.be_var.get())), 'ok')

    def append_log(self, line):
        self.txt.insert('end', line + '\n')
        self.txt.see('end')

    def scan(self):
        """列出所有小呆蟲（VID 1EA7）的 USB 介面，連不上時用來判斷問題。"""
        be = self.app.choose_backend()
        if be is None:
            self.app.log(_t('沒有可用的 USB 存取方式'))
            return
        try:
            devs = be.list_devices(0x1EA7, 0)
        except Exception as e:  # noqa
            self.app.log(_t('列出裝置失敗：%s') % e)
            return
        self.app.log(_t('用 %s 找到 %d 個小呆蟲（VID 1EA7）介面：') % (_t(be.name), len(devs)))
        for d in devs:
            extra = ''
            if d.pid == 0x0907:
                extra = _t('  ← 鍵盤')
            elif d.pid in (0x005B, 0x005A):
                extra = _t('  ← 螢幕模組')
            self.app.log('   ' + d.describe() + extra)
        if not devs:
            self.app.log(_t('   （沒有）請確認鍵盤用線接上、撥到有線模式'))

    def test(self):
        """只讀測試：查版本、型號、矩陣，不會改任何東西。"""
        if self.app.session is None:
            self.app.toast(_t('先按上方「連線」'), 'warn')
            return
        s = self.app.session

        def job(p):
            return s.probe(), s.read_matrix()

        def done(r):
            info, mx = r
            self.app.log(_t('只讀測試成功：FWID 0x%08X 版本 %s 型號 %d 矩陣 %dx%d')
                         % (info['FWID'], P.version_text(info['FWVersion']), info['ModelID'], mx[0], mx[1]))
        self.app.worker.run(job, done, lambda e, tb: self.app.log(_t('只讀測試失敗：%s') % e))

    def save_log(self):
        p = filedialog.asksaveasfilename(title=_t('儲存記錄'), defaultextension='.txt', initialfile=_t('GK87Pro記錄.txt'))
        if p:
            with open(p, 'w', encoding='utf-8') as f:
                f.write('\n'.join(self.app.log_lines))
